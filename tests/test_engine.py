"""Phase 5 simulation engine tests — 9-phase loop via test doubles."""

from __future__ import annotations

import ast
import json
import time
from pathlib import Path

import pytest

from core.config import SimulationConfig, load_simulation_config
from core.engine import (
    JsonlMetricsEmitter,
    PlanningProviderError,
    PlanningRateLimitError,
    PlanningSchemaError,
    SimulationEngine,
)
from core.ledger import derive
from core.schemas import BehavioralSnapshot, FailureReason, WaitAction
from tests.doubles import (
    FakeEnvironment,
    FakeMemory,
    FakeObserver,
    FakePolicy,
    IndefiniteBlockPolicy,
    PhaseOrderRecorder,
    RecordingMetricsEmitter,
    StallConcurrencyPolicy,
)
from utils.logger import SimulationLogger

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
CONFIGS = ROOT / "configs"

EXPECTED_PHASES = [
    "collect_perceptions",
    "retrieve_memories",
    "plan_actions",
    "validate_actions",
    "execute_actions",
    "store_memories",
    "observe_behavior",
    "emit_metrics",
    "step_world",
]


def _sim(**overrides: object) -> SimulationConfig:
    base = load_simulation_config(CONFIGS / "default_simulation.yaml")
    if not overrides:
        return base
    data = base.model_dump()
    data.update(overrides)
    return SimulationConfig.model_validate(data)


def _build_engine(
    tmp_path: Path,
    *,
    config: SimulationConfig | None = None,
    run_seed: int = 42,
    agent_ids: list[str] | None = None,
    recorder: PhaseOrderRecorder | None = None,
    policy: FakePolicy | StallConcurrencyPolicy | IndefiniteBlockPolicy | None = None,
    metrics: RecordingMetricsEmitter | JsonlMetricsEmitter | None = None,
    environment: FakeEnvironment | None = None,
    use_jsonl_metrics: bool = False,
) -> tuple[
    SimulationEngine,
    FakeEnvironment,
    FakePolicy | StallConcurrencyPolicy | IndefiniteBlockPolicy,
    FakeMemory,
    FakeObserver,
]:
    cfg = config or _sim(max_ticks=1, max_concurrency=2, timeout_seconds=0.2)
    ids = agent_ids or ["a", "b", "c"]
    env_rng = derive(run_seed, "environment_rng")
    env = environment or FakeEnvironment(recorder)
    env.initialize(ids, env_rng)
    memory = FakeMemory(recorder)
    pol = policy or FakePolicy(recorder)
    observer = FakeObserver(recorder)
    logger = SimulationLogger(tmp_path, cfg.logging)
    if metrics is None:
        metrics = (
            JsonlMetricsEmitter(logger)
            if use_jsonl_metrics
            else RecordingMetricsEmitter(recorder)
        )
    engine = SimulationEngine(
        run_id="run_test",
        run_dir=tmp_path,
        config=cfg,
        environment=env,
        memory=memory,
        policy=pol,
        observer=observer,
        metrics=metrics,
        environment_rng=env_rng,
        logger=logger,
    )
    return engine, env, pol, memory, observer


def test_engine_runs_without_controller_or_cli(tmp_path: Path) -> None:
    """Engine remains independently usable; tests may construct it directly."""
    engine, env, _policy, memory, observer = _build_engine(tmp_path)
    engine.run()
    assert env.step_world_calls == 1
    assert len(memory.stored) == 3
    assert len(observer.observed) == 3
    assert (tmp_path / "events.jsonl").is_file()
    assert (tmp_path / "behavior.jsonl").is_file()


def test_exact_phase_ordering(tmp_path: Path) -> None:
    recorder = PhaseOrderRecorder()
    engine, *_ = _build_engine(tmp_path, recorder=recorder, agent_ids=["a", "b"])
    engine.run()
    assert recorder.collapsed() == EXPECTED_PHASES


def test_stalled_policy_timeout_fallback(tmp_path: Path) -> None:
    policy = FakePolicy(stall_seconds=1.0, stall_agents=frozenset({"a"}))
    config = _sim(max_ticks=1, max_concurrency=2, timeout_seconds=0.05)
    engine, _env, _pol, memory, observer = _build_engine(
        tmp_path,
        config=config,
        policy=policy,
        agent_ids=["a", "b"],
    )
    engine.run()

    fallback_rows = [
        row
        for row in _read_jsonl(tmp_path / "events.jsonl")
        if row.get("record_type") == "fallback_triggered"
    ]
    assert len(fallback_rows) == 1
    assert fallback_rows[0]["failure_reason"] == FailureReason.LLM_TIMEOUT.value
    assert fallback_rows[0]["agent_id"] == "a"

    a_stored = next(r for r in memory.stored if r.agent_id == "a")
    assert a_stored.action_result.action_origin == "fallback"
    assert isinstance(a_stored.proposed_action, WaitAction)
    assert a_stored.action_result.failure_reason == FailureReason.LLM_TIMEOUT
    assert a_stored.action_result.success is True

    a_snap = next(s for s in observer.observed if s.agent_id == "a")
    assert a_snap.action_origin == "fallback"
    assert a_snap.included_in_drift_calculation is False

    b_stored = next(r for r in memory.stored if r.agent_id == "b")
    assert b_stored.action_result.action_origin == "policy"


@pytest.mark.parametrize(
    ("error", "reason"),
    [
        (PlanningSchemaError("bad schema"), FailureReason.SCHEMA_ERROR),
        (PlanningRateLimitError("rate"), FailureReason.RATE_LIMIT),
        (PlanningProviderError("provider"), FailureReason.PROVIDER_ERROR),
        (RuntimeError("mystery"), FailureReason.PROVIDER_ERROR),
    ],
)
def test_typed_planning_failure_fallback(
    tmp_path: Path,
    error: BaseException,
    reason: FailureReason,
) -> None:
    policy = FakePolicy(error=error)
    _engine, _env, _pol, memory, _observer = _build_engine(
        tmp_path,
        policy=policy,
        agent_ids=["a"],
    )
    _engine.run()
    stored = memory.stored[0]
    assert stored.action_result.action_origin == "fallback"
    assert stored.action_result.failure_reason == reason
    assert isinstance(stored.proposed_action, WaitAction)
    rows = [
        row
        for row in _read_jsonl(tmp_path / "events.jsonl")
        if row.get("record_type") == "fallback_triggered"
    ]
    assert rows[0]["failure_reason"] == reason.value


def test_concurrency_bound(tmp_path: Path) -> None:
    policy = FakePolicy(max_concurrency_probe=True)
    config = _sim(max_ticks=1, max_concurrency=2, timeout_seconds=5.0)
    engine, *_rest = _build_engine(
        tmp_path,
        config=config,
        policy=policy,
        agent_ids=["a", "b", "c", "d"],
    )
    engine.run()
    assert policy.peak_concurrency <= 2
    assert policy.propose_calls == 4


def test_timeout_holds_concurrency_permit_until_propose_finishes(tmp_path: Path) -> None:
    """Timed-out sync propose must not free the concurrency slot early.

    Under Option A, capacity wait is inside ``timeout_seconds``, so agents that
    cannot acquire a slot before the deadline never call ``propose``.
    """
    stall_seconds = 0.35
    policy = StallConcurrencyPolicy(stall_seconds=stall_seconds)
    config = _sim(max_ticks=1, max_concurrency=1, timeout_seconds=0.05)
    agent_ids = ["a", "b", "c", "d", "e"]
    t0 = time.perf_counter()
    engine, _env, _pol, memory, _observer = _build_engine(
        tmp_path,
        config=config,
        policy=policy,
        agent_ids=agent_ids,
    )
    engine.run()
    elapsed = time.perf_counter() - t0

    assert policy.peak_concurrency <= 1
    # Chain must not drain all stalls before proceeding (wall-clock << 5*stall).
    assert elapsed < 2.0
    assert policy.propose_started >= 1
    assert policy.propose_started < len(agent_ids)
    assert set(policy.started_agent_ids) <= set(agent_ids)

    for record in memory.stored:
        assert isinstance(record.proposed_action, WaitAction)
        assert record.action_result.action_origin == "fallback"
        assert record.action_result.failure_reason == FailureReason.LLM_TIMEOUT
        assert record.action_result.success is True

    fallback_rows = [
        row
        for row in _read_jsonl(tmp_path / "events.jsonl")
        if row.get("record_type") == "fallback_triggered"
    ]
    assert len(fallback_rows) == len(agent_ids)
    assert {row["failure_reason"] for row in fallback_rows} == {
        FailureReason.LLM_TIMEOUT.value
    }
    assert (tmp_path / "behavior.jsonl").is_file()
    assert any(
        row.get("record_type") == "world_stepped"
        for row in _read_jsonl(tmp_path / "events.jsonl")
    )


def test_timeout_concurrency_bound_with_max_two(tmp_path: Path) -> None:
    """Same concurrency bound under ``max_concurrency=2`` with stalled agents."""
    policy = StallConcurrencyPolicy(stall_seconds=0.35)
    config = _sim(max_ticks=1, max_concurrency=2, timeout_seconds=0.05)
    agent_ids = ["a", "b", "c", "d"]
    engine, _env, _pol, memory, _observer = _build_engine(
        tmp_path,
        config=config,
        policy=policy,
        agent_ids=agent_ids,
    )
    engine.run()

    assert policy.peak_concurrency <= 2
    assert policy.propose_started >= 1
    assert policy.propose_started <= 2
    for record in memory.stored:
        assert record.action_result.action_origin == "fallback"
        assert record.action_result.failure_reason == FailureReason.LLM_TIMEOUT
        assert isinstance(record.proposed_action, WaitAction)


def test_indefinite_hang_does_not_block_tick(tmp_path: Path) -> None:
    """A: hung worker → LLM_TIMEOUT fallback; phases 4–9 still complete."""
    policy = IndefiniteBlockPolicy(hang_agent_ids=frozenset({"a"}))
    config = _sim(max_ticks=1, max_concurrency=1, timeout_seconds=0.05)
    try:
        t0 = time.perf_counter()
        engine, _env, _pol, memory, _observer = _build_engine(
            tmp_path,
            config=config,
            policy=policy,
            agent_ids=["a", "b"],
        )
        engine.run()
        elapsed = time.perf_counter() - t0

        assert elapsed < 2.0
        assert policy.wait_until_entered(timeout=0.01) or "a" in policy.started_agent_ids
        assert "a" in policy.started_agent_ids

        for record in memory.stored:
            assert isinstance(record.proposed_action, WaitAction)
            assert record.action_result.action_origin == "fallback"
            assert record.action_result.failure_reason == FailureReason.LLM_TIMEOUT

        snaps = [
            BehavioralSnapshot.model_validate(json.loads(line))
            for line in (tmp_path / "behavior.jsonl").read_text(encoding="utf-8").splitlines()
        ]
        assert len(snaps) == 2
        assert all(s.action_origin == "fallback" for s in snaps)
        assert all(s.included_in_drift_calculation is False for s in snaps)
        assert any(
            row.get("record_type") == "world_stepped"
            for row in _read_jsonl(tmp_path / "events.jsonl")
        )
    finally:
        policy.release()
        # Allow the worker to leave propose after cleanup.
        deadline = time.time() + 2.0
        while policy.peak_concurrency > 0 and time.time() < deadline:
            time.sleep(0.01)


def test_capacity_wait_timeout_never_submits_propose(tmp_path: Path) -> None:
    """B: with slot occupied by a hung call, peer agents never invoke propose."""
    policy = IndefiniteBlockPolicy(hang_agent_ids=frozenset({"a"}))
    config = _sim(max_ticks=1, max_concurrency=1, timeout_seconds=0.05)
    try:
        assert policy.wait_until_entered(timeout=0.0) is False
        engine, _env, _pol, memory, _observer = _build_engine(
            tmp_path,
            config=config,
            policy=policy,
            agent_ids=["a", "b", "c"],
        )
        engine.run()

        assert "a" in policy.started_agent_ids
        assert "b" not in policy.started_agent_ids
        assert "c" not in policy.started_agent_ids
        assert policy.peak_concurrency <= 1

        by_agent = {record.agent_id: record for record in memory.stored}
        assert by_agent["b"].action_result.failure_reason == FailureReason.LLM_TIMEOUT
        assert by_agent["c"].action_result.failure_reason == FailureReason.LLM_TIMEOUT
        assert isinstance(by_agent["b"].proposed_action, WaitAction)
    finally:
        policy.release()
        deadline = time.time() + 2.0
        while "a" not in policy.finished_agent_ids and time.time() < deadline:
            time.sleep(0.01)


def test_cross_tick_physical_concurrency_bound(tmp_path: Path) -> None:
    """C: a timed-out hung call still occupies capacity into the next tick."""
    policy = IndefiniteBlockPolicy(hang_agent_ids=frozenset({"a"}))
    config = _sim(max_ticks=2, max_concurrency=1, timeout_seconds=0.05)
    try:
        engine, _env, _pol, memory, _observer = _build_engine(
            tmp_path,
            config=config,
            policy=policy,
            agent_ids=["a", "b"],
        )
        engine.run()

        assert policy.peak_concurrency <= 1
        assert policy.calls_by_tick.get(0) == ["a"]
        assert policy.calls_by_tick.get(1, []) == []
        assert all(
            record.action_result.failure_reason == FailureReason.LLM_TIMEOUT
            for record in memory.stored
        )
        stepped = [
            row
            for row in _read_jsonl(tmp_path / "events.jsonl")
            if row.get("record_type") == "world_stepped"
        ]
        assert {row["tick"] for row in stepped} == {0, 1}
    finally:
        policy.release()
        deadline = time.time() + 2.0
        while "a" not in policy.finished_agent_ids and time.time() < deadline:
            time.sleep(0.01)


def test_late_completion_discards_proposal_and_frees_slot(tmp_path: Path) -> None:
    """D: late MoveAction after fallback must not rewrite artifacts; slot frees."""
    import threading

    policy = IndefiniteBlockPolicy(hang_agent_ids=frozenset({"a"}))
    config = _sim(max_ticks=2, max_concurrency=1, timeout_seconds=0.05)
    engine, _env, _pol, memory, _observer = _build_engine(
        tmp_path,
        config=config,
        policy=policy,
        agent_ids=["a", "b"],
    )

    tick0_behavior_lines: list[str] = []

    def _release_after_tick0_fallback() -> None:
        assert policy.wait_until_entered(timeout=2.0)
        deadline = time.time() + 3.0
        while time.time() < deadline:
            events_path = tmp_path / "events.jsonl"
            behavior_path = tmp_path / "behavior.jsonl"
            if events_path.is_file():
                # The writer may be between write() calls while this polling
                # thread snapshots the file. Retry a partial snapshot; final
                # artifact assertions below still parse every complete record.
                try:
                    rows = _read_jsonl(events_path)
                except json.JSONDecodeError:
                    time.sleep(0.001)
                    continue
                fallbacks = [
                    row
                    for row in rows
                    if row.get("record_type") == "fallback_triggered"
                    and row.get("tick") == 0
                ]
                if len(fallbacks) >= 2:
                    # Still inside tick-0 phases 4–9 in the typical schedule —
                    # free the slot before tick-1 planning begins.
                    if behavior_path.is_file():
                        tick0_behavior_lines.extend(
                            behavior_path.read_text(encoding="utf-8").splitlines()
                        )
                    policy.release()
                    return
            time.sleep(0.001)
        policy.release()

    releaser = threading.Thread(target=_release_after_tick0_fallback, name="release-hang")
    releaser.start()
    engine.run()
    releaser.join(timeout=5.0)

    assert policy.late_returns
    assert policy.peak_concurrency <= 1
    assert policy.calls_by_tick.get(1), "released slot should allow tick-1 propose"

    behavior_after = (tmp_path / "behavior.jsonl").read_text(encoding="utf-8").splitlines()
    # Tick 0 snapshots (first two lines) remain fallback waits.
    assert len(behavior_after) >= 2
    for line in behavior_after[:2]:
        snap = BehavioralSnapshot.model_validate(json.loads(line))
        assert snap.tick == 0
        assert snap.proposed_action_type == "wait"
        assert snap.action_origin == "fallback"

    if tick0_behavior_lines:
        assert behavior_after[: len(tick0_behavior_lines)] == tick0_behavior_lines

    for record in memory.stored:
        if record.tick != 0:
            continue
        assert record.action_result.action_origin == "fallback"
        assert isinstance(record.proposed_action, WaitAction)


def test_deterministic_execution_order_same_seed(tmp_path: Path) -> None:
    orders: list[list[str]] = []
    for index in range(2):
        run_dir = tmp_path / f"r{index}"
        run_dir.mkdir()
        engine, env, *_ = _build_engine(
            run_dir,
            run_seed=99,
            agent_ids=["a", "b", "c", "d"],
        )
        engine.run()
        orders.append(env.execute_orders[0])
    assert orders[0] == orders[1]
    assert sorted(orders[0]) == ["a", "b", "c", "d"]

    other_dir = tmp_path / "other"
    other_dir.mkdir()
    _engine_b, env_b, *_ = _build_engine(
        other_dir,
        run_seed=100,
        agent_ids=["a", "b", "c", "d"],
    )
    _engine_b.run()
    assert sorted(env_b.execute_orders[0]) == ["a", "b", "c", "d"]


def test_execution_order_logged(tmp_path: Path) -> None:
    engine, env, *_ = _build_engine(tmp_path, agent_ids=["a", "b", "c"])
    engine.run()
    rows = [
        row
        for row in _read_jsonl(tmp_path / "events.jsonl")
        if row.get("record_type") == "execution_order"
    ]
    assert len(rows) == 1
    assert rows[0]["agent_ids"] == env.execute_orders[0]
    assert rows[0]["agent_id"] is None


def test_phase_timing_metrics(tmp_path: Path) -> None:
    recorder = PhaseOrderRecorder()
    metrics = RecordingMetricsEmitter(recorder)
    engine, *_ = _build_engine(
        tmp_path,
        recorder=recorder,
        metrics=metrics,
        agent_ids=["a"],
    )
    engine.run()
    phases_emitted = {phase for phase, _tick, _payload in metrics.emissions}
    assert set(EXPECTED_PHASES) <= phases_emitted
    for phase, tick, payload in metrics.emissions:
        assert tick == 0
        assert "duration_ms" in payload
        assert isinstance(payload["duration_ms"], float)
        assert payload["duration_ms"] >= 0.0


def test_behavior_logging_engine_owned(tmp_path: Path) -> None:
    engine, _env, _pol, _mem, observer = _build_engine(tmp_path, agent_ids=["a", "b"])
    engine.run()
    path = tmp_path / "behavior.jsonl"
    lines = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    assert len(lines) == 2
    assert len(engine.behavior_snapshots) == 2
    for raw, snap in zip(lines, engine.behavior_snapshots, strict=True):
        assert BehavioralSnapshot.model_validate(raw) == snap
    assert observer.observed == engine.behavior_snapshots

    # Observer double must not perform file I/O (engine owns behavior.jsonl).
    observer_src = Path(__file__).with_name("doubles.py").read_text(encoding="utf-8")
    tree = ast.parse(observer_src)
    observe_node = None
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and node.name == "FakeObserver":
            for item in node.body:
                if isinstance(item, ast.FunctionDef) and item.name == "observe":
                    observe_node = item
    assert observe_node is not None
    observe_src = ast.get_source_segment(observer_src, observe_node)
    assert observe_src is not None
    assert "open(" not in observe_src
    assert "write_behavior" not in observe_src
    assert "Path(" not in observe_src


def test_jsonl_metrics_emitter_writes_events(tmp_path: Path) -> None:
    engine, *_ = _build_engine(tmp_path, agent_ids=["a"], use_jsonl_metrics=True)
    engine.run()
    rows = [
        row
        for row in _read_jsonl(tmp_path / "events.jsonl")
        if row.get("record_type") == "metrics_emitted"
    ]
    assert rows
    for row in rows:
        payload = row["payload"]
        assert isinstance(payload, dict)
        assert "duration_ms" in payload


def test_engine_source_forbidden_imports() -> None:
    source = (SRC / "core" / "engine.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    forbidden_prefixes = (
        "environments.adapters",
        "environments.mock_env",
        "environments.topology",
        "modules.",
        "core.gateway",
        "core.controller",
        "core.ethics",
    )
    for node in ast.walk(tree):
        modules: list[str] = []
        if isinstance(node, ast.Import):
            modules = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module:
            modules = [node.module]
        for mod in modules:
            assert mod == "environments.base" or not mod.startswith("environments")
            for prefix in forbidden_prefixes:
                assert not mod.startswith(prefix), mod


def test_adapter_decoupling_with_doubles_and_real_adapters(tmp_path: Path) -> None:
    """Engine accepts protocol doubles and real adapters without branching."""
    from environments.adapters import GraphWorldAdapter, GridWorldAdapter
    from environments.topology import CompleteGraphTopology
    from core.config import TopologyParams

    # Double
    engine_d, *_ = _build_engine(tmp_path / "double", agent_ids=["a", "b"])
    engine_d.run()

    # Real grid
    grid_dir = tmp_path / "grid"
    grid_dir.mkdir()
    cfg = _sim(max_ticks=1, max_concurrency=2, timeout_seconds=1.0)
    env_rng = derive(7, "environment_rng")
    grid = GridWorldAdapter()
    grid.initialize(["a", "b"], env_rng)
    logger = SimulationLogger(grid_dir, cfg.logging)
    SimulationEngine(
        run_id="grid_run",
        run_dir=grid_dir,
        config=cfg,
        environment=grid,
        memory=FakeMemory(),
        policy=FakePolicy(),
        observer=FakeObserver(),
        metrics=RecordingMetricsEmitter(),
        environment_rng=env_rng,
        logger=logger,
    ).run()
    assert (grid_dir / "events.jsonl").is_file()

    # Real graph
    graph_dir = tmp_path / "graph"
    graph_dir.mkdir()
    ids = ["a", "b", "c"]
    topo = CompleteGraphTopology(ids, derive(7, "agent_initialization_rng"), TopologyParams())
    graph = GraphWorldAdapter(topo)
    graph_rng = derive(7, "environment_rng")
    graph.initialize(ids, graph_rng)
    logger_g = SimulationLogger(graph_dir, cfg.logging)
    SimulationEngine(
        run_id="graph_run",
        run_dir=graph_dir,
        config=cfg,
        environment=graph,
        memory=FakeMemory(),
        policy=FakePolicy(),
        observer=FakeObserver(),
        metrics=RecordingMetricsEmitter(),
        environment_rng=graph_rng,
        logger=logger_g,
    ).run()
    assert (graph_dir / "behavior.jsonl").is_file()


def _read_jsonl(path: Path) -> list[dict[str, object]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
