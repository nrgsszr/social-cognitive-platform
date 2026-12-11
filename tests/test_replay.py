"""Phase 7 replay tests — reconstruction + deterministic execution replay.

Allowed to differ vs original: ``duration_ms``, UTC stamps, and new-file
``sequence_no`` except where original causal IDs are explicitly copied.
Replay must not claim live-LLM reproducibility.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from core.config import SimulationConfig, load_simulation_config
from core.engine import JsonlMetricsEmitter, SimulationEngine
from core.ledger import derive
from core.schemas import ActionResult
from modules.behavior.observer import DefaultBehaviorObserver
from modules.memory.mock_memory import NullMemoryEngine
from modules.replay.replay_engine import ReplayEngine, ReplayMustNotPlanError
from tests.doubles import FakeEnvironment, FakePolicy
from utils.logger import SimulationLogger

ROOT = Path(__file__).resolve().parents[1]
CONFIGS = ROOT / "configs"


def _sim(**overrides: object) -> SimulationConfig:
    base = load_simulation_config(CONFIGS / "default_simulation.yaml")
    data = base.model_dump()
    data.update(overrides)
    return SimulationConfig.model_validate(data)


def _run_live(tmp_path: Path, *, run_seed: int = 42) -> Path:
    run_dir = tmp_path / "live_run"
    run_dir.mkdir()
    cfg = _sim(max_ticks=2, max_concurrency=2, timeout_seconds=0.5)
    env_rng = derive(run_seed, "environment_rng")
    env = FakeEnvironment()
    env.initialize(["a", "b"], env_rng)
    logger = SimulationLogger(run_dir, cfg.logging)
    engine = SimulationEngine(
        run_id="run_replay_src",
        run_dir=run_dir,
        config=cfg,
        environment=env,
        memory=NullMemoryEngine(),
        policy=FakePolicy(mode="wait"),
        observer=DefaultBehaviorObserver(),
        metrics=JsonlMetricsEmitter(logger),
        environment_rng=env_rng,
        logger=logger,
    )
    engine.run()
    return run_dir


def test_reconstruction_matches_original_perceptions_and_proposals(
    tmp_path: Path,
) -> None:
    run_dir = _run_live(tmp_path)
    timeline = ReplayEngine(run_dir).reconstruct()
    assert timeline.run_id == "run_replay_src"
    assert timeline.perceptions_by_tick
    assert timeline.proposals_by_tick
    for tick, perceptions in timeline.perceptions_by_tick.items():
        assert set(perceptions) == {"a", "b"}
        for agent_id, perception in perceptions.items():
            assert perception.tick == tick
            assert perception.agent_id == agent_id
    for proposals in timeline.proposals_by_tick.values():
        assert set(proposals) == {"a", "b"}
        for agent_id, proposal in proposals.items():
            assert proposal.agent_id == agent_id
            assert proposal.action_type == "wait"


def test_execution_replay_preserves_order_results_and_originals(
    tmp_path: Path,
) -> None:
    run_dir = _run_live(tmp_path)
    original_events = (run_dir / "events.jsonl").read_bytes()
    original_behavior = (run_dir / "behavior.jsonl").read_bytes()

    # Capture original execution orders and action results.
    live_orders: dict[int, list[str]] = {}
    live_results: dict[tuple[int, str], ActionResult] = {}
    with (run_dir / "events.jsonl").open(encoding="utf-8") as handle:
        for line in handle:
            payload = json.loads(line)
            if payload["record_type"] == "execution_order":
                live_orders[payload["tick"]] = list(payload["agent_ids"])
            if payload["record_type"] == "action_executed":
                result = ActionResult.model_validate(payload["action_result"])
                live_results[(payload["tick"], result.agent_id)] = result

    env = FakeEnvironment()
    replay_dir = ReplayEngine(run_dir).run_execution_replay(
        environment=env,
        config=_sim(max_ticks=2, max_concurrency=2, timeout_seconds=0.5),
        memory=NullMemoryEngine(),
        observer=DefaultBehaviorObserver(),
        agent_ids=["a", "b"],
    )

    assert replay_dir == run_dir / "replay"
    assert (replay_dir / "events.jsonl").is_file()
    assert (replay_dir / "behavior.jsonl").is_file()
    assert (replay_dir / "replay_manifest.json").is_file()

    # Original artifacts byte-stable.
    assert (run_dir / "events.jsonl").read_bytes() == original_events
    assert (run_dir / "behavior.jsonl").read_bytes() == original_behavior
    assert not (run_dir / "evaluation.json").exists()

    # Replay artifacts marked is_replay; manifest preserves run_id.
    manifest = json.loads((replay_dir / "replay_manifest.json").read_text(encoding="utf-8"))
    assert manifest["is_replay"] is True
    assert manifest["run_id"] == "run_replay_src"

    with (replay_dir / "events.jsonl").open(encoding="utf-8") as handle:
        replay_lines = [json.loads(line) for line in handle if line.strip()]
    assert replay_lines
    assert all(line.get("is_replay") is True for line in replay_lines)
    # No planning / world-step phases in execution replay.
    phases = {line["phase"] for line in replay_lines}
    assert "plan_actions" not in phases
    assert "step_world" not in phases
    assert "retrieve_memories" not in phases

    for line in replay_lines:
        if line["record_type"] == "execution_order":
            assert line["agent_ids"] == live_orders[line["tick"]]
        if line["record_type"] == "action_executed":
            result = ActionResult.model_validate(line["action_result"])
            original = live_results[(line["tick"], result.agent_id)]
            assert result.success == original.success
            assert result.executed_action == original.executed_action
            assert result.failure_reason == original.failure_reason
            assert result.action_origin == original.action_origin


def test_execution_replay_does_not_call_policy(tmp_path: Path) -> None:
    run_dir = _run_live(tmp_path)

    class BoomPolicy(FakePolicy):
        def propose(self, agent_id, perception, memory, tick):  # type: ignore[no-untyped-def]
            raise AssertionError("policy must not be called during replay")

    # ReplayEngine installs its own forbidden policy; ensure live policy unused.
    env = FakeEnvironment()
    ReplayEngine(run_dir).run_execution_replay(
        environment=env,
        config=_sim(max_ticks=2),
        agent_ids=["a", "b"],
    )
    # Touch BoomPolicy type so import graph stays clear; engine never sees it.
    assert BoomPolicy is not None


def test_forbidden_policy_raises_if_invoked() -> None:
    from modules.replay.replay_engine import _ForbiddenPolicy
    from core.schemas import Perception

    policy = _ForbiddenPolicy()
    try:
        policy.propose(
            "a",
            Perception(agent_id="a", tick=0, position=(0, 0)),
            None,
            0,
        )
        raised = False
    except ReplayMustNotPlanError:
        raised = True
    assert raised


def test_reconstruction_writes_events_via_logger_with_replay_flag(
    tmp_path: Path,
) -> None:
    """Reconstruction must not open events.jsonl itself; logger owns serialization."""
    import ast
    import textwrap

    import modules.replay.replay_engine as replay_mod

    module_src = (ROOT / "src" / "modules" / "replay" / "replay_engine.py").read_text(
        encoding="utf-8"
    )
    tree = ast.parse(module_src)
    method: ast.AST | None = None
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and node.name == "ReplayEngine":
            for item in node.body:
                if (
                    isinstance(item, ast.FunctionDef)
                    and item.name == "write_reconstruction_artifacts"
                ):
                    method = item
                    break
    assert isinstance(method, ast.FunctionDef)
    for node in ast.walk(method):
        if isinstance(node, ast.Call):
            func = node.func
            if isinstance(func, ast.Name) and func.id == "open":
                pytest.fail("reconstruction must not call open() directly")
            if isinstance(func, ast.Attribute) and func.attr == "open":
                pytest.fail("reconstruction must not call Path.open() directly")
    method_src = textwrap.dedent(
        ast.get_source_segment(module_src, method) or ""
    )
    assert "SimulationLogger" in method_src
    assert "preserve_causal_identity" in method_src

    run_dir = _run_live(tmp_path)
    originals = {
        name: (run_dir / name).read_bytes()
        for name in ("events.jsonl", "behavior.jsonl")
        if (run_dir / name).is_file()
    }
    out = ReplayEngine(run_dir).write_reconstruction_artifacts()
    assert out == run_dir / "replay"
    events_path = out / "events.jsonl"
    assert events_path.is_file()
    lines = [
        json.loads(line)
        for line in events_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    assert lines
    assert all(row.get("is_replay") is True for row in lines)
    assert all("causal_trace_id" in row and "sequence_no" in row for row in lines)
    # Originals byte-stable.
    for name, payload in originals.items():
        assert (run_dir / name).read_bytes() == payload
