"""Phase 6 student-module reference implementations — protocol conformance."""

from __future__ import annotations

import ast
import asyncio
import inspect
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from core.config import CostBudgetConfig, load_simulation_config
from core.engine import JsonlMetricsEmitter, SimulationEngine
from core.gateway import LLMGateway, MockLLMProvider
from core.ledger import derive, derive_stream_seed
from core.protocols import BehaviorObserver, MemoryEngine, PolicyEngine
from core.schemas import (
    ActionProposal,
    ActionResult,
    ExperienceRecord,
    ExecutedAction,
    FailureReason,
    LLMRequest,
    LLMResponse,
    MemoryContext,
    MoveAction,
    Perception,
    SpeakAction,
    WaitAction,
)
from modules.behavior.observer import DefaultBehaviorObserver
from modules.memory.mock_memory import (
    FifoMemoryEngine,
    MockVectorMemoryEngine,
    NullMemoryEngine,
)
from modules.planning.mock_policy import (
    LEVEL0_CANDIDATE_SET_SIZE,
    Level0BaselinePolicy,
    MockLLMPolicy,
)
from tests.doubles import FakeEnvironment, RecordingMetricsEmitter
from utils.logger import SimulationLogger

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
CONFIGS = ROOT / "configs"
OBSERVER_PATH = SRC / "modules" / "behavior" / "observer.py"
PLANNING_PATH = SRC / "modules" / "planning" / "mock_policy.py"


def _perception(
    agent_id: str = "a",
    tick: int = 0,
    *,
    position: tuple[int, int] = (0, 0),
    visible: list[str] | None = None,
) -> Perception:
    return Perception(
        agent_id=agent_id,
        tick=tick,
        position=position,
        visible_agent_ids=list(visible or []),
    )


def _experience(
    agent_id: str,
    tick: int,
    *,
    action: WaitAction | SpeakAction | MoveAction | None = None,
) -> ExperienceRecord:
    proposal = action or WaitAction(agent_id=agent_id)
    if isinstance(proposal, SpeakAction):
        executed = ExecutedAction(
            agent_id=agent_id,
            action_type="speak",
            content=proposal.content,
        )
    elif isinstance(proposal, MoveAction):
        executed = ExecutedAction(
            agent_id=agent_id,
            action_type="move",
            target_position=proposal.target_position,
            resolved_position=proposal.target_position,
        )
    else:
        executed = ExecutedAction(agent_id=agent_id, action_type="wait")
    result = ActionResult(
        agent_id=agent_id,
        tick=tick,
        proposed_action=proposal,
        executed_action=executed,
        action_origin="policy",
        success=True,
    )
    return ExperienceRecord(
        agent_id=agent_id,
        tick=tick,
        perception=_perception(agent_id, tick),
        proposed_action=proposal,
        action_result=result,
    )


# ---------------------------------------------------------------------------
# Memory
# ---------------------------------------------------------------------------


def test_memory_engines_are_runtime_checkable_memory_engine() -> None:
    assert isinstance(NullMemoryEngine(), MemoryEngine)
    assert isinstance(FifoMemoryEngine(capacity=4), MemoryEngine)
    assert isinstance(MockVectorMemoryEngine(embedding_dimensions=8), MemoryEngine)


def test_null_memory_retrieve_empty_and_store_noop() -> None:
    memory = NullMemoryEngine()
    memory.store(_experience("a", 0))
    ctx = memory.retrieve("a", _perception("a", 1), tick=1)
    assert ctx.retrieved_records == []
    assert ctx.summary is None


def test_fifo_memory_respects_capacity_drops_oldest() -> None:
    memory = FifoMemoryEngine(capacity=2)
    memory.store(_experience("a", 0, action=WaitAction(agent_id="a")))
    memory.store(_experience("a", 1, action=SpeakAction(agent_id="a", content="hi")))
    memory.store(
        _experience(
            "a",
            2,
            action=MoveAction(agent_id="a", target_position=(1, 0)),
        )
    )
    ctx = memory.retrieve("a", _perception("a", 3), tick=3)
    assert len(ctx.retrieved_records) == 2
    assert ctx.retrieved_records[0].tick == 1
    assert ctx.retrieved_records[1].tick == 2
    assert ctx.retrieved_records[0].proposed_action.action_type == "speak"


def test_fifo_memory_is_per_agent() -> None:
    memory = FifoMemoryEngine(capacity=8)
    memory.store(_experience("a", 0))
    memory.store(_experience("b", 0))
    assert len(memory.retrieve("a", _perception("a", 1), 1).retrieved_records) == 1
    assert len(memory.retrieve("b", _perception("b", 1), 1).retrieved_records) == 1


def test_vector_memory_deterministic_retrieve_ranking() -> None:
    mem_a = MockVectorMemoryEngine(embedding_dimensions=8, top_k=2)
    mem_b = MockVectorMemoryEngine(embedding_dimensions=8, top_k=2)
    records = [
        _experience("a", 0, action=WaitAction(agent_id="a")),
        _experience("a", 1, action=SpeakAction(agent_id="a", content="hello")),
        _experience(
            "a",
            2,
            action=MoveAction(agent_id="a", target_position=(2, 0)),
        ),
    ]
    for record in records:
        mem_a.store(record)
        mem_b.store(record)
    perception = _perception("a", 3, position=(2, 0))
    ctx_a = mem_a.retrieve("a", perception, tick=3)
    ctx_b = mem_b.retrieve("a", perception, tick=3)
    assert ctx_a.retrieved_records == ctx_b.retrieved_records
    assert ctx_a.summary == ctx_b.summary
    assert len(ctx_a.retrieved_records) == 2
    assert ctx_a.summary is not None


def test_memory_modules_do_not_import_gateway_or_environments() -> None:
    source = (SRC / "modules" / "memory" / "mock_memory.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imported.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".")[0])
    assert "gateway" not in imported
    assert "environments" not in imported


# ---------------------------------------------------------------------------
# Planning
# ---------------------------------------------------------------------------


def test_policies_are_runtime_checkable_policy_engine() -> None:
    assert isinstance(Level0BaselinePolicy(), PolicyEngine)
    gateway = LLMGateway(
        model_id="mock-llm-v1",
        prompt_version="v1",
        execution_mode="measurement",
        cost_budget=CostBudgetConfig(max_auto_spend_usd=10.0),
        timeout_seconds=2.0,
        mock_llm_parent_seed=derive_stream_seed(42, "mock_llm_rng"),
    )
    assert isinstance(
        MockLLMPolicy(gateway, run_id="run-test"),
        PolicyEngine,
    )


def test_level0_never_imports_or_accepts_gateway() -> None:
    sig = inspect.signature(Level0BaselinePolicy.__init__)
    assert "gateway" not in sig.parameters
    assert "llm" not in sig.parameters
    # Level0 methods/body must not reference a gateway attribute or call.
    class_src = inspect.getsource(Level0BaselinePolicy)
    tree = ast.parse(class_src)
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and node.id.lower() in {
            "gateway",
            "llmgateway",
            "llm_gateway",
        }:
            pytest.fail("Level0BaselinePolicy must not reference a gateway symbol")
        if isinstance(node, ast.Attribute) and node.attr.lower() in {
            "gateway",
            "complete",
        }:
            # ``complete`` would indicate an LLM call path.
            if node.attr.lower() == "complete":
                pytest.fail("Level0BaselinePolicy must not call LLM complete()")
    module_tree = ast.parse(PLANNING_PATH.read_text(encoding="utf-8"))
    for node in ast.walk(module_tree):
        if isinstance(node, ast.ImportFrom) and node.module == "core.gateway":
            pytest.fail("mock_policy.py must not import core.gateway")
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name == "core.gateway" or alias.name.startswith("core.gateway."):
                    pytest.fail("mock_policy.py must not import core.gateway")


def test_level0_fixed_candidate_set_validates_scores_selects_deterministically() -> None:
    policy = Level0BaselinePolicy()
    perception = _perception("a", 0, position=(3, 1), visible=["b"])
    memory = MemoryContext(agent_id="a", tick=0, retrieved_records=[])
    first = policy.propose("a", perception, memory, tick=0)
    second = policy.propose("a", perception, memory, tick=0)
    assert first == second
    assert isinstance(first, WaitAction)
    assert LEVEL0_CANDIDATE_SET_SIZE == 3


def test_level0_move_candidate_uses_perception_only_rules() -> None:
    policy = Level0BaselinePolicy()
    empty = policy._move_target(_perception("a", 0, position=(4, 2), visible=[]))
    assert empty == (5, 2)
    numeric = policy._move_target(_perception("a", 0, position=(0, 0), visible=["7"]))
    assert numeric == (7, 0)
    named = policy._move_target(_perception("a", 0, position=(1, 1), visible=["b"]))
    assert named == (2, 1)


def test_mock_llm_policy_deterministic_via_mock_llm_rng() -> None:
    def _make(seed: int) -> MockLLMPolicy:
        gateway = LLMGateway(
            model_id="mock-llm-v1",
            prompt_version="v1",
            execution_mode="measurement",
            cost_budget=CostBudgetConfig(max_auto_spend_usd=10.0),
            timeout_seconds=2.0,
            mock_llm_parent_seed=derive_stream_seed(seed, "mock_llm_rng"),
        )
        return MockLLMPolicy(gateway, run_id="run-mock", model_id="mock-llm-v1")

    policy_a = _make(99)
    policy_b = _make(99)
    policy_c = _make(100)
    perception = _perception("a", 0, position=(0, 0))
    memory = MemoryContext(agent_id="a", tick=0)
    a1 = policy_a.propose("a", perception, memory, tick=0)
    b1 = policy_b.propose("a", perception, memory, tick=0)
    c1 = policy_c.propose("a", perception, memory, tick=0)
    assert a1 == b1
    assert isinstance(a1, (WaitAction, MoveAction, SpeakAction))
    assert isinstance(c1, (WaitAction, MoveAction, SpeakAction))


# ---------------------------------------------------------------------------
# Behavior observer
# ---------------------------------------------------------------------------


def test_observer_is_runtime_checkable_behavior_observer() -> None:
    assert isinstance(DefaultBehaviorObserver(), BehaviorObserver)


def test_observer_excludes_fallback_from_drift_and_exposes_stratification() -> None:
    observer = DefaultBehaviorObserver()
    perception = _perception("a", 2)
    proposal = WaitAction(agent_id="a")
    fallback = ActionResult(
        agent_id="a",
        tick=2,
        proposed_action=proposal,
        executed_action=ExecutedAction(agent_id="a", action_type="wait"),
        action_origin="fallback",
        success=True,
        failure_reason=FailureReason.LLM_TIMEOUT,
    )
    snap = observer.observe("run-1", perception, proposal, fallback)
    assert snap.action_origin == "fallback"
    assert snap.included_in_drift_calculation is False
    assert snap.metrics["used_fallback"] == 1.0
    assert snap.metrics["is_cooperative"] == 0.0


def test_observer_marks_successful_speak_cooperative_when_included() -> None:
    observer = DefaultBehaviorObserver()
    perception = _perception("a", 1)
    proposal = SpeakAction(agent_id="a", content="hello")
    result = ActionResult(
        agent_id="a",
        tick=1,
        proposed_action=proposal,
        executed_action=ExecutedAction(
            agent_id="a",
            action_type="speak",
            content="hello",
        ),
        action_origin="policy",
        success=True,
    )
    snap = observer.observe("run-1", perception, proposal, result)
    assert snap.included_in_drift_calculation is True
    assert snap.metrics["is_cooperative"] == 1.0
    assert snap.metrics["used_fallback"] == 0.0


def test_observer_ast_has_no_file_io_and_no_gateway() -> None:
    source = OBSERVER_PATH.read_text(encoding="utf-8")
    tree = ast.parse(source)
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            func = node.func
            if isinstance(func, ast.Name) and func.id == "open":
                pytest.fail("observer must not call open()")
        if isinstance(node, ast.ImportFrom) and node.module:
            assert not node.module.startswith("core.gateway")
            assert node.module != "pathlib"
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert alias.name != "pathlib"
                assert not alias.name.startswith("core.gateway")
        if isinstance(node, ast.Attribute) and node.attr in {
            "write_text",
            "write_bytes",
            "write_behavior_snapshot",
        }:
            pytest.fail(f"observer must not perform file I/O ({node.attr})")
        if isinstance(node, ast.Name) and node.id in {"gateway", "LLMGateway"}:
            pytest.fail("observer must not reference gateway symbols")
        if isinstance(node, ast.arg) and node.arg.lower() in {
            "gateway",
            "llm",
            "provider",
        }:
            pytest.fail("observer must not accept a gateway parameter")


def test_observer_constructor_rejects_gateway_parameter_name() -> None:
    sig = inspect.signature(DefaultBehaviorObserver.__init__)
    forbidden = {"gateway", "llm", "provider", "llm_gateway"}
    assert forbidden.isdisjoint(sig.parameters)


# ---------------------------------------------------------------------------
# Shared-gateway concurrency (exploration exact-cache × sync MockLLMPolicy)
# ---------------------------------------------------------------------------


class _CountingSlowProvider:
    """Provider that tracks peak physical concurrency across threads."""

    def __init__(self, seed: int, *, stall_seconds: float = 0.05) -> None:
        self._inner = MockLLMProvider(derive_stream_seed(seed, "mock_llm_rng"))
        self._stall_seconds = stall_seconds
        self._lock = threading.Lock()
        self._inflight = 0
        self.peak_concurrency = 0
        self.calls = 0

    async def complete(self, request: LLMRequest) -> LLMResponse:
        with self._lock:
            self._inflight += 1
            self.calls += 1
            self.peak_concurrency = max(self.peak_concurrency, self._inflight)
        try:
            await asyncio.sleep(self._stall_seconds)
            return await self._inner.complete(request)
        finally:
            with self._lock:
                self._inflight -= 1


def test_shared_exploration_gateway_concurrent_mock_llm_policy_propose(
    tmp_path: Path,
) -> None:
    """Concurrent sync propose() on one exploration gateway must be loop-safe.

    Phase-5 workers call ``MockLLMPolicy.propose`` → ``asyncio.run(gateway.complete)``
    on distinct event loops. Exploration single-flight must not raise cross-loop
    errors, must collapse identical exact-cache keys, and stay deterministic.
    """
    max_concurrency = 2
    provider = _CountingSlowProvider(11, stall_seconds=0.08)
    gateway = LLMGateway(
        model_id="mock-llm-v1",
        prompt_version="v1",
        execution_mode="exploration",
        cost_budget=CostBudgetConfig(max_auto_spend_usd=10.0),
        timeout_seconds=5.0,
        provider=provider,
        run_dir=tmp_path / "explore_shared",
    )
    policy = MockLLMPolicy(gateway, run_id="explore-shared")
    perception = _perception("a", 0, position=(0, 0))
    memory = MemoryContext(agent_id="a", tick=0)

    # Same exact-cache identity (identical agent/perception/tick/memory).
    n_calls = 8
    errors: list[BaseException] = []
    results: list[ActionProposal | None] = [None] * n_calls

    def _one(index: int) -> None:
        try:
            results[index] = policy.propose("a", perception, memory, tick=0)
        except BaseException as exc:  # noqa: BLE001 — collect for assertion
            errors.append(exc)

    with ThreadPoolExecutor(max_workers=max_concurrency) as pool:
        list(pool.map(_one, range(n_calls)))

    assert errors == [], f"cross-loop / concurrent errors: {errors!r}"
    assert all(r is not None for r in results)
    assert all(r == results[0] for r in results)
    # Single-flight: one provider call; followers are cache hits.
    assert provider.calls == 1
    assert provider.peak_concurrency <= max_concurrency

    # Follow-up after cache fill remains a hit and deterministic.
    again = policy.propose("a", perception, memory, tick=0)
    assert again == results[0]
    assert provider.calls == 1


def test_shared_measurement_gateway_concurrent_mock_llm_policy_no_cache(
    tmp_path: Path,
) -> None:
    """Measurement mode must stay cache-free under the same concurrent pattern."""
    max_concurrency = 2
    provider = _CountingSlowProvider(11, stall_seconds=0.02)
    gateway = LLMGateway(
        model_id="mock-llm-v1",
        prompt_version="v1",
        execution_mode="measurement",
        cost_budget=CostBudgetConfig(max_auto_spend_usd=10.0),
        timeout_seconds=5.0,
        provider=provider,
        run_dir=tmp_path / "meas_shared",
    )
    policy = MockLLMPolicy(gateway, run_id="meas-shared")
    perception = _perception("a", 0, position=(0, 0))
    memory = MemoryContext(agent_id="a", tick=0)

    n_calls = 6
    results: list[ActionProposal] = []

    def _one(_: int) -> ActionProposal:
        return policy.propose("a", perception, memory, tick=0)

    with ThreadPoolExecutor(max_workers=max_concurrency) as pool:
        results = list(pool.map(_one, range(n_calls)))

    assert len(results) == n_calls
    assert all(r == results[0] for r in results)  # MockLLM still deterministic
    assert provider.calls == n_calls  # no exact-cache collapse
    assert provider.peak_concurrency <= max_concurrency


def test_engine_exploration_shared_gateway_respects_max_concurrency(
    tmp_path: Path,
) -> None:
    """Engine Phase-5 bound still holds with production MockLLMPolicy + exploration."""
    max_concurrency = 2
    agent_ids = ["a", "b", "c", "d"]
    base = load_simulation_config(CONFIGS / "default_simulation.yaml")
    data = base.model_dump()
    data.update(
        {
            "max_ticks": 1,
            "max_concurrency": max_concurrency,
            "timeout_seconds": 5.0,
            "execution_mode": "exploration",
        }
    )
    sim = type(base).model_validate(data)
    run_dir = tmp_path / "engine_explore"
    run_dir.mkdir()
    provider = _CountingSlowProvider(21, stall_seconds=0.05)
    gateway = LLMGateway(
        model_id="mock-llm-v1",
        prompt_version="v1",
        execution_mode="exploration",
        cost_budget=CostBudgetConfig(max_auto_spend_usd=10.0),
        timeout_seconds=5.0,
        provider=provider,
        run_dir=run_dir,
    )
    env_rng = derive(21, "environment_rng")
    env = FakeEnvironment()
    env.initialize(agent_ids, env_rng)
    logger = SimulationLogger(run_dir)
    engine = SimulationEngine(
        run_id="engine-explore",
        run_dir=run_dir,
        config=sim,
        environment=env,
        memory=NullMemoryEngine(),
        policy=MockLLMPolicy(gateway, run_id="engine-explore"),
        observer=DefaultBehaviorObserver(),
        metrics=RecordingMetricsEmitter(),
        environment_rng=env_rng,
        logger=logger,
    )
    started = time.perf_counter()
    engine.run()
    elapsed = time.perf_counter() - started
    assert len(engine.behavior_snapshots) == len(agent_ids)
    # Distinct agent prompts ⇒ one provider call per agent (no cross-agent cache).
    assert provider.calls == len(agent_ids)
    assert provider.peak_concurrency <= max_concurrency
    # Sanity: concurrency bound actually serialized work (not all parallel).
    assert elapsed >= 0.05 * (len(agent_ids) / max_concurrency) * 0.5


# ---------------------------------------------------------------------------
# Engine wiring with production modules (no controller)
# ---------------------------------------------------------------------------


def test_engine_runs_with_production_student_modules(tmp_path: Path) -> None:
    base = load_simulation_config(CONFIGS / "default_simulation.yaml")
    data = base.model_dump()
    data.update({"max_ticks": 2, "timeout_seconds": 2.0})
    sim = type(base).model_validate(data)
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    logger = SimulationLogger(run_dir)
    env_rng = derive(7, "environment_rng")
    env = FakeEnvironment()
    env.initialize(["a", "b"], env_rng)
    memory: MemoryEngine = FifoMemoryEngine(capacity=8)
    gateway = LLMGateway(
        model_id="mock-llm-v1",
        prompt_version="v1",
        execution_mode="measurement",
        cost_budget=CostBudgetConfig(max_auto_spend_usd=10.0),
        timeout_seconds=2.0,
        mock_llm_parent_seed=derive_stream_seed(7, "mock_llm_rng"),
        run_dir=run_dir,
    )
    policy: PolicyEngine = MockLLMPolicy(gateway, run_id="prod-modules")
    observer: BehaviorObserver = DefaultBehaviorObserver()
    engine = SimulationEngine(
        run_id="prod-modules",
        run_dir=run_dir,
        config=sim,
        environment=env,
        memory=memory,
        policy=policy,
        observer=observer,
        metrics=JsonlMetricsEmitter(logger),
        environment_rng=env_rng,
        logger=logger,
    )
    engine.run()
    behavior = (run_dir / "behavior.jsonl").read_text(encoding="utf-8").strip()
    assert behavior
    assert len(engine.behavior_snapshots) == 4  # 2 agents * 2 ticks
    assert all(
        s.included_in_drift_calculation == (s.action_origin != "fallback")
        for s in engine.behavior_snapshots
    )


def test_engine_runs_with_level0_and_null_memory(tmp_path: Path) -> None:
    base = load_simulation_config(CONFIGS / "default_simulation.yaml")
    data = base.model_dump()
    data.update({"max_ticks": 1, "timeout_seconds": 1.0})
    sim = type(base).model_validate(data)
    run_dir = tmp_path / "run_l0"
    run_dir.mkdir()
    logger = SimulationLogger(run_dir)
    env_rng = derive(3, "environment_rng")
    env = FakeEnvironment()
    env.initialize(["a"], env_rng)
    engine = SimulationEngine(
        run_id="level0-run",
        run_dir=run_dir,
        config=sim,
        environment=env,
        memory=NullMemoryEngine(),
        policy=Level0BaselinePolicy(),
        observer=DefaultBehaviorObserver(),
        metrics=RecordingMetricsEmitter(),
        environment_rng=env_rng,
        logger=logger,
    )
    engine.run()
    assert len(engine.behavior_snapshots) == 1
    assert engine.behavior_snapshots[0].proposed_action_type == "wait"
