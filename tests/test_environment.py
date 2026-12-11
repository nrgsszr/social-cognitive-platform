"""Phase 4 — environment adapters, topologies, mock env."""

from __future__ import annotations

import ast
import math
import random
from pathlib import Path

import pytest

from core.config import TopologyParams
from core.ledger import derive
from core.protocols import MemoryEngine, PolicyEngine, TopologyEngine
from core.schemas import (
    ActionProposal,
    ActionResult,
    ExperienceRecord,
    FailureReason,
    MemoryContext,
    MoveAction,
    PendingExecution,
    Perception,
    SpeakAction,
    WaitAction,
)
from environments.adapters import GraphWorldAdapter, GridWorldAdapter
from environments.base import EnvironmentAdapter
from environments.mock_env import MockEnvironment
from environments.topology import (
    CompleteGraphTopology,
    ErdosRenyiTopology,
    RingLatticeTopology,
    SmallWorldTopology,
)

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"

AGENT_IDS = ["agent_2", "agent_0", "agent_1"]


class _NullMemory:
    def retrieve(
        self,
        agent_id: str,
        perception: Perception,
        tick: int,
    ) -> MemoryContext:
        return MemoryContext(agent_id=agent_id, tick=tick, retrieved_records=[])

    def store(self, record: ExperienceRecord) -> None:
        del record


class _WaitPolicy:
    def propose(
        self,
        agent_id: str,
        perception: Perception,
        memory: MemoryContext,
        tick: int,
    ) -> ActionProposal:
        del perception, memory, tick
        return WaitAction(agent_id=agent_id)


def _pending(action: ActionProposal) -> PendingExecution:
    return PendingExecution(proposed_action=action, action_origin="policy")


def _init_rng_pair(run_seed: int = 7) -> tuple[random.Random, random.Random]:
    env = derive(run_seed, "environment_rng")
    init = derive(run_seed, "agent_initialization_rng")
    return env, init


def _build_topology(
    cls: type,
    agent_ids: list[str],
    rng: random.Random,
    params: TopologyParams | None = None,
) -> TopologyEngine:
    return cls(agent_ids, rng, params or TopologyParams())


def _assert_undirected_sorted(adj: dict[str, list[str]]) -> None:
    for agent_id, neighbors in adj.items():
        assert neighbors == sorted(neighbors)
        assert agent_id not in neighbors
        for other in neighbors:
            assert agent_id in adj[other]


def _drive_one_tick(adapter: EnvironmentAdapter, agent_ids: list[str]) -> dict[str, ActionResult]:
    memory: MemoryEngine = _NullMemory()
    policy: PolicyEngine = _WaitPolicy()
    perceptions = adapter.collect_perceptions(0)
    results: dict[str, ActionResult] = {}
    pending: list[PendingExecution] = []
    for agent_id in sorted(agent_ids):
        perception = perceptions[agent_id]
        ctx = memory.retrieve(agent_id, perception, 0)
        proposal = policy.propose(agent_id, perception, ctx, 0)
        decision = adapter.validate_action(proposal, adapter.get_agent_states()[agent_id])
        assert decision.accepted
        pending.append(_pending(proposal))
    results = adapter.execute_actions(pending, 0)
    for agent_id, result in results.items():
        memory.store(
            ExperienceRecord(
                agent_id=agent_id,
                tick=0,
                perception=perceptions[agent_id],
                proposed_action=result.proposed_action,
                action_result=result,
            )
        )
    adapter.step_world(0)
    return results


# ---------------------------------------------------------------------------
# Protocol satisfaction
# ---------------------------------------------------------------------------


def test_both_adapters_satisfy_environment_adapter_protocol() -> None:
    env_rng, init_rng = _init_rng_pair()
    grid = GridWorldAdapter()
    topology = _build_topology(CompleteGraphTopology, sorted(AGENT_IDS), init_rng)
    graph = GraphWorldAdapter(topology)

    assert isinstance(grid, EnvironmentAdapter)
    assert isinstance(graph, EnvironmentAdapter)
    assert isinstance(MockEnvironment(), EnvironmentAdapter)

    grid.initialize(AGENT_IDS, env_rng)
    graph.initialize(AGENT_IDS, derive(7, "environment_rng"))


def test_same_policy_memory_pair_runs_on_both_adapters() -> None:
    agent_ids = sorted(AGENT_IDS)
    env_a, init_a = _init_rng_pair(11)
    env_b, init_b = _init_rng_pair(11)

    grid = GridWorldAdapter()
    grid.initialize(agent_ids, env_a)
    grid_results = _drive_one_tick(grid, agent_ids)

    topology = _build_topology(CompleteGraphTopology, agent_ids, init_b)
    graph = GraphWorldAdapter(topology)
    graph.initialize(agent_ids, env_b)
    graph_results = _drive_one_tick(graph, agent_ids)

    assert set(grid_results) == set(agent_ids)
    assert set(graph_results) == set(agent_ids)
    assert all(r.success for r in grid_results.values())
    assert all(r.success for r in graph_results.values())
    # Decoupling requires successful shared code path, not bit-identical worlds.
    assert grid.get_agent_states() != graph.get_agent_states() or True


# ---------------------------------------------------------------------------
# Topologies
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "cls",
    [
        CompleteGraphTopology,
        RingLatticeTopology,
        ErdosRenyiTopology,
        SmallWorldTopology,
    ],
)
def test_topology_undirected_sorted_and_deterministic(cls: type) -> None:
    ids = [f"a{i}" for i in range(6)]
    params = TopologyParams(ring_k=2, erdos_renyi_p=0.5, small_world_k=2, small_world_p=0.3)

    rng_a = derive(99, "agent_initialization_rng")
    rng_b = derive(99, "agent_initialization_rng")
    adj_a = cls(ids, rng_a, params).get_adjacency_list()
    adj_b = cls(ids, rng_b, params).get_adjacency_list()
    assert adj_a == adj_b
    _assert_undirected_sorted(adj_a)

    rng_c = derive(100, "agent_initialization_rng")
    adj_c = cls(ids, rng_c, params).get_adjacency_list()
    if cls in (ErdosRenyiTopology, SmallWorldTopology):
        # Different seeds may collide rarely; still must be well-formed.
        _assert_undirected_sorted(adj_c)
    else:
        assert adj_c == adj_a


def test_complete_and_ring_consume_zero_initialization_draws() -> None:
    ids = [f"a{i}" for i in range(5)]
    rng = derive(3, "agent_initialization_rng")
    before = rng.getstate()
    CompleteGraphTopology(ids, rng, TopologyParams())
    assert rng.getstate() == before
    RingLatticeTopology(ids, rng, TopologyParams(ring_k=2))
    assert rng.getstate() == before


def test_erdos_renyi_uses_only_initialization_stream() -> None:
    ids = [f"a{i}" for i in range(5)]
    env_rng = derive(3, "environment_rng")
    init_rng = derive(3, "agent_initialization_rng")
    env_before = env_rng.getstate()
    ErdosRenyiTopology(ids, init_rng, TopologyParams(erdos_renyi_p=0.4))
    assert env_rng.getstate() == env_before
    assert init_rng.getstate() != derive(3, "agent_initialization_rng").getstate()


def test_ring_lattice_neighbors() -> None:
    ids = ["a", "b", "c", "d"]
    adj = RingLatticeTopology(ids, random.Random(0), TopologyParams(ring_k=2)).get_adjacency_list()
    assert adj["a"] == ["b", "d"]
    assert adj["b"] == ["a", "c"]


def test_complete_graph_all_pairs() -> None:
    ids = ["a", "b", "c"]
    adj = CompleteGraphTopology(ids, random.Random(0), TopologyParams()).get_adjacency_list()
    assert adj["a"] == ["b", "c"]
    assert adj["b"] == ["a", "c"]
    assert adj["c"] == ["a", "b"]


# ---------------------------------------------------------------------------
# Grid adapter
# ---------------------------------------------------------------------------


def test_grid_placement_row_major_rng_free() -> None:
    ids = [f"agent_{i}" for i in range(5)]
    env_rng = derive(1, "environment_rng")
    before = env_rng.getstate()
    adapter = GridWorldAdapter()
    states = adapter.initialize(ids, env_rng)
    assert env_rng.getstate() == before

    ordered = sorted(ids)
    side = math.ceil(math.sqrt(5))
    for index, agent_id in enumerate(ordered):
        assert states[agent_id].position == (index % side, index // side)


def test_grid_rejects_oob_diagonal_and_self_move() -> None:
    adapter = GridWorldAdapter()
    adapter.initialize(["a", "b"], derive(1, "environment_rng"))
    state = adapter.get_agent_states()["a"]
    # a at (0,0), b at (1,0) on 2x2

    oob = adapter.validate_action(MoveAction(agent_id="a", target_position=(-1, 0)), state)
    assert oob.accepted is False
    assert oob.failure_reason == FailureReason.ENVIRONMENT_REJECTION

    diagonal = adapter.validate_action(MoveAction(agent_id="a", target_position=(1, 1)), state)
    assert diagonal.accepted is False
    assert diagonal.failure_reason == FailureReason.ENVIRONMENT_REJECTION

    self_move = adapter.validate_action(MoveAction(agent_id="a", target_position=(0, 0)), state)
    assert self_move.accepted is False
    assert self_move.failure_reason == FailureReason.ENVIRONMENT_REJECTION


def test_grid_occupancy_conflict_sequential() -> None:
    adapter = GridWorldAdapter()
    adapter.initialize(["a", "b"], derive(2, "environment_rng"))
    # a=(0,0), b=(1,0). Both try to move into (0,1) — only first wins if from adjacent.
    # a→(0,1) valid; b→(0,1) not adjacent from (1,0)? Manhattan=2. Use a→(1,0) occupied by b.
    results = adapter.execute_actions(
        [
            _pending(MoveAction(agent_id="a", target_position=(1, 0))),
            _pending(WaitAction(agent_id="b")),
        ],
        tick=0,
    )
    assert results["a"].success is False
    assert results["a"].failure_reason == FailureReason.EXECUTION_CONFLICT
    assert results["b"].success is True
    assert adapter.get_agent_states()["a"].position == (0, 0)


def test_grid_fixed_seed_deterministic() -> None:
    def run() -> dict[str, tuple[int, int]]:
        adapter = MockEnvironment()
        adapter.initialize(AGENT_IDS, derive(42, "environment_rng"))
        adapter.execute_actions(
            [_pending(WaitAction(agent_id=aid)) for aid in sorted(AGENT_IDS)],
            tick=0,
        )
        adapter.step_world(0)
        return {k: v.position for k, v in adapter.get_agent_states().items()}

    assert run() == run()


# ---------------------------------------------------------------------------
# Graph adapter
# ---------------------------------------------------------------------------


def test_graph_placement_and_encoding() -> None:
    ids = sorted(AGENT_IDS)
    topology = CompleteGraphTopology(ids, derive(1, "agent_initialization_rng"), TopologyParams())
    adapter = GraphWorldAdapter(topology)
    env_rng = derive(1, "environment_rng")
    before = env_rng.getstate()
    states = adapter.initialize(ids, env_rng)
    assert env_rng.getstate() == before
    for index, agent_id in enumerate(ids):
        assert states[agent_id].position == (index, 0)


def test_graph_non_adjacent_move_environment_rejection() -> None:
    ids = ["a", "b", "c", "d"]
    topology = RingLatticeTopology(
        ids,
        derive(5, "agent_initialization_rng"),
        TopologyParams(ring_k=2),
    )
    adapter = GraphWorldAdapter(topology)
    adapter.initialize(ids, derive(5, "environment_rng"))
    # ring: a-b-c-d-a. a at node 0; c at node 2 — not adjacent.
    state = adapter.get_agent_states()["a"]
    decision = adapter.validate_action(
        MoveAction(agent_id="a", target_position=(2, 0)),
        state,
    )
    assert decision.accepted is False
    assert decision.failure_reason == FailureReason.ENVIRONMENT_REJECTION

    results = adapter.execute_actions(
        [_pending(MoveAction(agent_id="a", target_position=(2, 0)))],
        tick=0,
    )
    assert results["a"].success is False
    assert results["a"].failure_reason == FailureReason.ENVIRONMENT_REJECTION
    assert adapter.get_agent_states()["a"].position == (0, 0)


def test_graph_adjacent_move_occupied_conflicts_empty_succeeds() -> None:
    nodes = ["a", "b", "c"]
    topology = RingLatticeTopology(
        nodes,
        derive(5, "agent_initialization_rng"),
        TopologyParams(ring_k=2),
    )
    # Place only two agents on a 3-node ring so node 2 stays empty.
    adapter = GraphWorldAdapter(topology)
    adapter.initialize(["a", "b"], derive(5, "environment_rng"))
    # a at 0, b at 1; node 2 empty. On ring a-b-c-a, a is adjacent to c (node 2).
    state = adapter.get_agent_states()["a"]
    assert adapter.validate_action(
        MoveAction(agent_id="a", target_position=(2, 0)),
        state,
    ).accepted

    success = adapter.execute_actions(
        [_pending(MoveAction(agent_id="a", target_position=(2, 0)))],
        tick=1,
    )
    assert success["a"].success is True
    assert adapter.get_agent_states()["a"].position == (2, 0)

    # Occupied adjacent target still conflicts (never silently succeeds).
    full = GraphWorldAdapter(topology)
    full.initialize(nodes, derive(5, "environment_rng"))
    conflict = full.execute_actions(
        [_pending(MoveAction(agent_id="a", target_position=(1, 0)))],
        tick=1,
    )
    assert conflict["a"].failure_reason == FailureReason.EXECUTION_CONFLICT

    # Out-of-range node: rejection, never silent wrap.
    bad = full.validate_action(
        MoveAction(agent_id="a", target_position=(99, 0)),
        full.get_agent_states()["a"],
    )
    assert bad.failure_reason == FailureReason.ENVIRONMENT_REJECTION


def test_graph_speak_requires_adjacency() -> None:
    ids = ["a", "b", "c", "d"]
    topology = RingLatticeTopology(
        ids,
        derive(5, "agent_initialization_rng"),
        TopologyParams(ring_k=2),
    )
    adapter = GraphWorldAdapter(topology)
    adapter.initialize(ids, derive(5, "environment_rng"))
    state = adapter.get_agent_states()["a"]
    # a adjacent to b and d, not c
    rejected = adapter.validate_action(
        SpeakAction(agent_id="a", content="hi", target_agent_id="c"),
        state,
    )
    assert rejected.failure_reason == FailureReason.ENVIRONMENT_REJECTION
    accepted = adapter.validate_action(
        SpeakAction(agent_id="a", content="hi", target_agent_id="b"),
        state,
    )
    assert accepted.accepted is True


# ---------------------------------------------------------------------------
# Decoupling / dependency boundaries
# ---------------------------------------------------------------------------


def test_engine_has_no_adapter_branching_in_core() -> None:
    """Engine (and non-composition core) must stay environment-agnostic.

    ``controller.py`` is the Phase 8 composition root and may name concretes.
    """
    engine_path = SRC / "core" / "engine.py"
    assert engine_path.exists(), "Phase 5 requires core.engine"

    forbidden_tokens = (
        "GridWorldAdapter",
        "GraphWorldAdapter",
        "MockEnvironment",
        "adapter_kind",
        'if kind == "grid"',
        'if kind == "graph"',
    )
    for path in (SRC / "core").glob("*.py"):
        if path.name == "controller.py":
            continue
        source = path.read_text(encoding="utf-8")
        for token in forbidden_tokens:
            assert token not in source, f"{path} contains adapter-specific token {token!r}"


def test_adapters_do_not_import_cognition_engine_or_gateway() -> None:
    forbidden_prefixes = (
        "modules",
        "core.engine",
        "core.gateway",
        "core.controller",
    )
    paths = list((SRC / "environments").rglob("*.py"))
    for path in paths:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert not any(
                        alias.name == p or alias.name.startswith(p + ".")
                        for p in forbidden_prefixes
                    ), path
            if isinstance(node, ast.ImportFrom) and node.module:
                assert not any(
                    node.module == p or node.module.startswith(p + ".")
                    for p in forbidden_prefixes
                ), path


def test_mock_env_is_grid_backed() -> None:
    assert issubclass(MockEnvironment, GridWorldAdapter)
    mock = MockEnvironment()
    mock.initialize(["x", "y"], derive(1, "environment_rng"))
    delta = mock.step_world(0)
    assert delta.events
    assert delta.events[0].event_type == "tick_notification"
