"""Phase 2 contract tests — full frozen schema / protocol / dependency coverage."""

from __future__ import annotations

import ast
import inspect
from pathlib import Path

import pytest
from pydantic import TypeAdapter, ValidationError

from core.config import (
    CostBudgetConfig,
    ExperimentConfig,
    ExperimentManifest,
    FallbackPolicyConfig,
    LoggingConfig,
    RunManifest,
    SimulationConfig,
    TopologyParams,
    load_experiment_config,
    load_simulation_config,
)
from core import protocols as core_protocols
from core.schemas import (
    SCHEMA_VERSION,
    PARENT_RNG_STREAM_NAMES,
    ActionExecutedLog,
    ActionProposal,
    ActionProposedLog,
    ActionResult,
    ActionValidatedLog,
    AgentArrivalEvent,
    AgentDepartureEvent,
    AgentState,
    BehaviorObservedLog,
    BehavioralSnapshot,
    CostLogRow,
    EngineLogRecord,
    EnvironmentConstraintEvent,
    EthicsAuditRecord,
    EvaluationReport,
    ExecutedAction,
    ExecutionOrderLog,
    ExperienceRecord,
    FailureReason,
    FallbackTriggeredLog,
    GoldenTrajectoryRecord,
    LLMRequest,
    LLMResponse,
    MatchedSeedContrast,
    MemoryContext,
    MemoryRetrievedLog,
    MemoryStoredLog,
    MetricsEmittedLog,
    MoveAction,
    PendingExecution,
    Perception,
    PerceptionCollectedLog,
    ProximityUpdateEvent,
    ResourceEvent,
    SocialEvent,
    SpeakAction,
    StateSnapshotLog,
    SystemWarningEvent,
    TickNotificationEvent,
    ValidationDecision,
    WaitAction,
    WorldDelta,
    WorldEvent,
    WorldSteppedLog,
)
from environments.base import EnvironmentAdapter

ROOT = Path(__file__).resolve().parents[1]
CONFIGS = ROOT / "configs"
SRC = ROOT / "src"

ACTION_ADAPTER = TypeAdapter(ActionProposal)
WORLD_EVENT_ADAPTER = TypeAdapter(WorldEvent)
ENGINE_LOG_ADAPTER = TypeAdapter(EngineLogRecord)


def _wait_result(*, origin: str = "policy", success: bool = True) -> ActionResult:
    proposal = WaitAction(agent_id="agent_0")
    if origin == "fallback":
        return ActionResult(
            agent_id="agent_0",
            tick=0,
            proposed_action=proposal,
            executed_action=ExecutedAction(agent_id="agent_0", action_type="wait")
            if success
            else None,
            action_origin="fallback",
            success=success,
            failure_reason=FailureReason.LLM_TIMEOUT,
        )
    return ActionResult(
        agent_id="agent_0",
        tick=0,
        proposed_action=proposal,
        executed_action=ExecutedAction(agent_id="agent_0", action_type="wait")
        if success
        else None,
        action_origin="policy",
        success=success,
        failure_reason=None if success else FailureReason.ENVIRONMENT_REJECTION,
    )


def _snapshot() -> BehavioralSnapshot:
    return BehavioralSnapshot(
        run_id="20260909T072000Z_default_smoke",
        agent_id="agent_0",
        tick=0,
        action_origin="policy",
        included_in_drift_calculation=True,
        proposed_action_type="wait",
        success=True,
        executed_action_type="wait",
        metrics={"is_cooperative": 0.0, "used_fallback": 0.0},
    )


def _run_manifest(**overrides: object) -> RunManifest:
    base: dict[str, object] = {
        "taxonomy_version": "phase1-closed-v1",
        "run_id": "20260909T072000Z_default_smoke",
        "experiment_id": "default_smoke",
        "run_seed": 42,
        "git_sha": "UNKNOWN",
        "lockfile_sha256": "abc",
        "started_at_utc": "20260909T072000Z",
        "model_id": "mock-llm-v1",
        "prompt_version": "v1",
        "prompt_template_sha256": "def",
        "embedding_model_id": "mock-emb-v1",
        "embedding_dimensions": 8,
        "max_concurrency": 4,
        "timeout_seconds": 5.0,
        "execution_mode": "measurement",
        "population_size": 5,
        "memory_type": "fifo",
        "policy_type": "mock_llm",
        "topology": "complete",
        "stream_seeds": {
            "environment_rng": 1,
            "conflict_resolution_rng": 2,
            "agent_initialization_rng": 3,
            "mock_llm_rng": 4,
        },
    }
    base.update(overrides)
    return RunManifest.model_validate(base)


def test_default_simulation_yaml_loads() -> None:
    cfg = load_simulation_config(CONFIGS / "default_simulation.yaml")
    assert isinstance(cfg, SimulationConfig)
    assert cfg.max_ticks == 10
    assert cfg.taxonomy_version == "phase1-closed-v1"
    assert cfg.execution_mode == "measurement"
    assert cfg.schema_version == SCHEMA_VERSION
    assert "dt" not in SimulationConfig.model_fields


def test_default_experiment_yaml_loads() -> None:
    cfg = load_experiment_config(CONFIGS / "default_experiment.yaml")
    assert cfg.topology == "complete"
    assert cfg.embedding_dimensions == 8
    assert cfg.condition_key() == "fifo|mock_llm|complete|mock-llm-v1|v1"
    assert "dt" not in ExperimentConfig.model_fields


def test_nested_config_defaults_and_validation() -> None:
    assert FallbackPolicyConfig().on_llm_timeout == "wait"
    assert LoggingConfig().events_filename.endswith(".jsonl")
    assert CostBudgetConfig().max_auto_spend_usd == 0.0
    assert TopologyParams().ring_k == 2
    with pytest.raises(ValidationError):
        LoggingConfig(events_filename="events.log")
    with pytest.raises(ValidationError):
        TopologyParams(ring_k=3)
    with pytest.raises(ValidationError):
        SimulationConfig(
            max_ticks=0,
            max_concurrency=1,
            timeout_seconds=1.0,
            taxonomy_version="phase1-closed-v1",
            execution_mode="measurement",
        )


def test_deep_config_immutability_nested_and_collections() -> None:
    """Measurement/scientific configs must reject nested and collection mutation."""
    sim = load_simulation_config(CONFIGS / "default_simulation.yaml")
    exp = load_experiment_config(CONFIGS / "default_experiment.yaml")

    def _set(obj: object, name: str, value: object) -> None:
        setattr(obj, name, value)

    with pytest.raises(ValidationError):
        _set(sim, "max_ticks", 99)
    with pytest.raises(ValidationError):
        _set(sim.fallback, "on_llm_timeout", "wait")
    with pytest.raises(ValidationError):
        _set(sim.logging, "jsonl_enabled", False)
    with pytest.raises(ValidationError):
        _set(sim.cost_budget, "max_auto_spend_usd", 1.0)
    with pytest.raises(ValidationError):
        _set(exp.topology_params, "erdos_renyi_p", 0.9)
    with pytest.raises(TypeError):
        exp.run_seeds[0] = 999  # type: ignore[index]
    with pytest.raises(AttributeError):
        exp.run_seeds.append(7)  # type: ignore[attr-defined]
    with pytest.raises(TypeError):
        exp.demographic_persona_attributes[0] = "x"  # type: ignore[index]
    with pytest.raises(AttributeError):
        exp.demographic_persona_attributes.append("age_band")  # type: ignore[attr-defined]


def test_schema_version_single_authority() -> None:
    from core import config as config_mod
    from core import constants as constants_mod
    from core import schemas as schemas_mod

    assert constants_mod.SCHEMA_VERSION == "1.0.0"
    assert config_mod.SCHEMA_VERSION is constants_mod.SCHEMA_VERSION
    assert schemas_mod.SCHEMA_VERSION is constants_mod.SCHEMA_VERSION
    sim = load_simulation_config(CONFIGS / "default_simulation.yaml")
    assert sim.schema_version == constants_mod.SCHEMA_VERSION


def test_manifest_models_and_exact_stream_keys() -> None:
    sim = load_simulation_config(CONFIGS / "default_simulation.yaml")
    exp = load_experiment_config(CONFIGS / "default_experiment.yaml")
    em = ExperimentManifest(
        experiment_id=exp.experiment_id,
        created_at_utc="20260909T072000Z",
        experiment_config=exp,
        simulation_config=sim,
        condition_key=exp.condition_key(),
    )
    assert em.schema_version == SCHEMA_VERSION
    manifest = _run_manifest()
    assert set(manifest.stream_seeds) == set(PARENT_RNG_STREAM_NAMES)
    with pytest.raises(ValidationError):
        _run_manifest(stream_seeds={"environment_rng": 1})
    with pytest.raises(ValidationError):
        _run_manifest(
            stream_seeds={
                "environment_rng": 1,
                "conflict_resolution_rng": 2,
                "agent_initialization_rng": 3,
                "mock_llm_rng": 4,
                "extra_rng": 5,
            }
        )


def test_agent_state_perception_memory_experience_round_trip() -> None:
    state = AgentState(agent_id="agent_0", position=(0, 0))
    perception = Perception(
        agent_id="agent_0",
        tick=0,
        position=(0, 0),
        events=[TickNotificationEvent(tick=0, event_id="0:tick_notification:0")],
    )
    result = _wait_result()
    experience = ExperienceRecord(
        agent_id="agent_0",
        tick=0,
        perception=perception,
        proposed_action=WaitAction(agent_id="agent_0"),
        action_result=result,
    )
    memory = MemoryContext(
        agent_id="agent_0",
        tick=0,
        retrieved_records=[experience],
    )
    for model in (state, perception, experience, memory):
        rebuilt = type(model).model_validate_json(model.model_dump_json())
        assert rebuilt == model
        assert rebuilt.schema_version == SCHEMA_VERSION
    with pytest.raises(ValidationError):
        AgentState(agent_id="bad:id", position=(0, 0))


def test_action_proposal_discriminator_and_unknown_rejected() -> None:
    move = ACTION_ADAPTER.validate_python(
        {"action_type": "move", "agent_id": "agent_0", "target_position": (1, 0)}
    )
    speak = ACTION_ADAPTER.validate_python(
        {"action_type": "speak", "agent_id": "agent_0", "content": "hello"}
    )
    wait = ACTION_ADAPTER.validate_python({"action_type": "wait", "agent_id": "agent_0"})
    assert isinstance(move, MoveAction)
    assert isinstance(speak, SpeakAction)
    assert isinstance(wait, WaitAction)
    with pytest.raises(ValidationError):
        ACTION_ADAPTER.validate_python({"action_type": "teleport", "agent_id": "agent_0"})
    with pytest.raises(ValidationError):
        SpeakAction(agent_id="agent_0", content="")


def test_executed_action_distinct_from_proposal_and_string() -> None:
    executed = ExecutedAction(
        agent_id="agent_0",
        action_type="move",
        target_position=(1, 0),
        resolved_position=(1, 0),
    )
    proposal = MoveAction(agent_id="agent_0", target_position=(1, 0))
    result = ActionResult(
        agent_id="agent_0",
        tick=0,
        proposed_action=proposal,
        executed_action=executed,
        action_origin="policy",
        success=True,
    )
    assert isinstance(result.executed_action, ExecutedAction)
    assert not isinstance(result.executed_action, str)
    assert type(result.executed_action) is not type(result.proposed_action)
    with pytest.raises(ValidationError):
        ActionResult(
            agent_id="agent_0",
            tick=0,
            proposed_action=WaitAction(agent_id="agent_0"),
            executed_action="wait",  # type: ignore[arg-type]
            action_origin="policy",
            success=True,
        )
    with pytest.raises(ValidationError):
        ExecutedAction(agent_id="agent_0", action_type="move", target_position=(1, 0))


def test_action_result_fallback_and_policy_invariants() -> None:
    ok_fallback = _wait_result(origin="fallback", success=True)
    assert ok_fallback.failure_reason is FailureReason.LLM_TIMEOUT
    assert ok_fallback.success is True
    with pytest.raises(ValidationError):
        ActionResult(
            agent_id="agent_0",
            tick=0,
            proposed_action=WaitAction(agent_id="agent_0"),
            executed_action=ExecutedAction(agent_id="agent_0", action_type="wait"),
            action_origin="policy",
            success=True,
            failure_reason=FailureReason.LLM_TIMEOUT,
        )
    with pytest.raises(ValidationError):
        ActionResult(
            agent_id="agent_0",
            tick=0,
            proposed_action=MoveAction(agent_id="agent_0", target_position=(1, 0)),
            executed_action=None,
            action_origin="fallback",
            success=False,
            failure_reason=FailureReason.LLM_TIMEOUT,
        )


@pytest.mark.parametrize(
    "reason",
    [
        FailureReason.LLM_TIMEOUT,
        FailureReason.SCHEMA_ERROR,
        FailureReason.RATE_LIMIT,
        FailureReason.PROVIDER_ERROR,
    ],
)
def test_policy_origin_rejects_every_planning_failure(reason: FailureReason) -> None:
    with pytest.raises(ValidationError, match="planning FailureReason"):
        ActionResult(
            agent_id="agent_0",
            tick=0,
            proposed_action=WaitAction(agent_id="agent_0"),
            executed_action=None,
            action_origin="policy",
            success=False,
            failure_reason=reason,
        )


def test_failure_reason_names_exact() -> None:
    assert {m.name for m in FailureReason} == {
        "LLM_TIMEOUT",
        "SCHEMA_ERROR",
        "RATE_LIMIT",
        "PROVIDER_ERROR",
        "INVALID_ACTION",
        "ENVIRONMENT_REJECTION",
        "EXECUTION_CONFLICT",
    }


def test_validation_decision_pending_execution_world_delta() -> None:
    accepted = ValidationDecision(accepted=True)
    pending = PendingExecution(
        proposed_action=WaitAction(agent_id="agent_0"),
        action_origin="policy",
    )
    delta = WorldDelta(tick=0, events=[], updated_states={})
    assert accepted.schema_version == SCHEMA_VERSION
    assert pending.planning_failure_reason is None
    assert delta.schema_version == SCHEMA_VERSION
    with pytest.raises(ValidationError):
        ValidationDecision(accepted=True, failure_reason=FailureReason.INVALID_ACTION)
    with pytest.raises(ValidationError):
        ValidationDecision(
            accepted=False,
            failure_reason=FailureReason.LLM_TIMEOUT,
        )


def test_behavioral_snapshot_fallback_excluded() -> None:
    snap = _snapshot()
    assert snap.included_in_drift_calculation is True
    with pytest.raises(ValidationError):
        BehavioralSnapshot(
            run_id="r",
            agent_id="agent_0",
            tick=0,
            action_origin="fallback",
            included_in_drift_calculation=True,
            proposed_action_type="wait",
            success=True,
        )


def test_world_event_union_eight_variants_ninth_rejected() -> None:
    payloads = [
        {
            "event_type": "resource_change",
            "tick": 0,
            "event_id": "0:resource_change:0",
            "resource_name": "food",
            "delta": 1.0,
        },
        {
            "event_type": "social_announcement",
            "tick": 0,
            "event_id": "0:social_announcement:0",
            "speaker_id": "agent_0",
            "content": "hi",
        },
        {"event_type": "tick_notification", "tick": 0, "event_id": "0:tick_notification:0"},
        {
            "event_type": "proximity_update",
            "tick": 0,
            "event_id": "0:proximity_update:0",
            "agent_id": "agent_0",
        },
        {
            "event_type": "environment_constraint",
            "tick": 0,
            "event_id": "0:environment_constraint:0",
            "constraint_code": "oob",
        },
        {
            "event_type": "system_warning",
            "tick": 0,
            "event_id": "0:system_warning:0",
            "warning_code": "slow",
        },
        {
            "event_type": "agent_arrival",
            "tick": 0,
            "event_id": "0:agent_arrival:0",
            "agent_id": "agent_0",
            "position": (0, 0),
        },
        {
            "event_type": "agent_departure",
            "tick": 0,
            "event_id": "0:agent_departure:0",
            "agent_id": "agent_0",
            "position": (0, 0),
        },
    ]
    events = [WORLD_EVENT_ADAPTER.validate_python(p) for p in payloads]
    assert len(events) == 8
    assert isinstance(events[0], ResourceEvent)
    assert isinstance(events[1], SocialEvent)
    assert isinstance(events[2], TickNotificationEvent)
    assert isinstance(events[3], ProximityUpdateEvent)
    assert isinstance(events[4], EnvironmentConstraintEvent)
    assert isinstance(events[5], SystemWarningEvent)
    assert isinstance(events[6], AgentArrivalEvent)
    assert isinstance(events[7], AgentDepartureEvent)
    with pytest.raises(ValidationError):
        WORLD_EVENT_ADAPTER.validate_python(
            {"event_type": "magic_burst", "tick": 0, "event_id": "0:magic_burst:0"}
        )


def _log_base(**extra: object) -> dict[str, object]:
    base: dict[str, object] = {
        "causal_trace_id": "run:0:collect_perceptions:agent_0:0",
        "run_id": "20260909T072000Z_default_smoke",
        "tick": 0,
        "phase": "collect_perceptions",
        "sequence_no": 0,
        "agent_id": "agent_0",
    }
    base.update(extra)
    return base


def test_engine_log_record_variants_and_round_trip() -> None:
    perception = Perception(agent_id="agent_0", tick=0, position=(0, 0))
    memory = MemoryContext(agent_id="agent_0", tick=0)
    proposal = WaitAction(agent_id="agent_0")
    decision = ValidationDecision(accepted=True)
    result = _wait_result()
    experience = ExperienceRecord(
        agent_id="agent_0",
        tick=0,
        perception=perception,
        proposed_action=proposal,
        action_result=result,
    )
    delta = WorldDelta(tick=0)
    variants = [
        PerceptionCollectedLog(
            **_log_base(phase="collect_perceptions"),
            perception=perception,
        ),
        MemoryRetrievedLog(**_log_base(phase="retrieve_memories"), memory=memory),
        ActionProposedLog(**_log_base(phase="plan_actions"), proposed_action=proposal),
        ActionValidatedLog(**_log_base(phase="validate_actions"), decision=decision),
        ActionExecutedLog(**_log_base(phase="execute_actions"), action_result=result),
        MemoryStoredLog(**_log_base(phase="store_memories"), record=experience),
        BehaviorObservedLog(**_log_base(phase="observe_behavior")),
        MetricsEmittedLog(
            **_log_base(phase="emit_metrics"),
            payload={"duration_ms": 1.0},
        ),
        WorldSteppedLog(**_log_base(phase="step_world", agent_id=None), delta=delta),
        FallbackTriggeredLog(
            **_log_base(phase="plan_actions"),
            failure_reason=FailureReason.SCHEMA_ERROR,
        ),
        ExecutionOrderLog(
            **_log_base(phase="execute_actions", agent_id=None),
            agent_ids=["agent_0", "agent_1"],
        ),
        StateSnapshotLog(
            **_log_base(phase="execute_actions", agent_id=None),
            states={"agent_0": AgentState(agent_id="agent_0", position=(0, 0))},
        ),
    ]
    assert len(variants) == 12
    for record in variants:
        parsed = ENGINE_LOG_ADAPTER.validate_json(record.model_dump_json())
        assert parsed.record_type == record.record_type
        assert parsed.schema_version == SCHEMA_VERSION
    with pytest.raises(ValidationError):
        ENGINE_LOG_ADAPTER.validate_python(_log_base(record_type="not_a_record"))


def test_cost_ethics_evaluation_golden_gateway_contracts() -> None:
    cost = CostLogRow(
        run_id="r",
        tick=0,
        agent_id="agent_0",
        model_id="mock-llm-v1",
        prompt_version="v1",
        input_tokens=1,
        output_tokens=2,
        latency_ms=3.0,
        cost_usd=0.0,
        cost_per_run=0.0,
        cost_per_agent_tick=0.0,
        cache_hit=False,
    )
    ethics = EthicsAuditRecord(
        experiment_id="default_smoke",
        approver="supervisor",
        notes="approved",
        approved_at_utc="20260909T072000Z",
        ethics_audit_reference="ethics:default_smoke:20260909T072000Z",
        demographic_persona_attributes=[],
    )
    evaluation = EvaluationReport(
        run_id="r",
        experiment_id="default_smoke",
        run_seed=42,
        n_agents=5,
        n_ticks=10,
        n_agent_observations=50,
        n_included_in_drift=40,
        n_fallback_excluded=10,
        cooperation_rate=0.1,
        drift_magnitude=0.0,
    )
    contrast = MatchedSeedContrast(
        paired_seed_count=1.0,
        mean_control=0.1,
        mean_treatment=0.2,
        mean_contrast=0.1,
        contrast_std=0.0,
        missing_seeds=0.0,
    )
    golden = GoldenTrajectoryRecord(
        trajectory_id="t0",
        ground_truth_phase="no_drift",
        snapshots=[_snapshot()],
    )
    req = LLMRequest(
        model_id="mock-llm-v1",
        prompt="p",
        prompt_version="v1",
        run_id="r",
        tick=0,
        agent_id="agent_0",
    )
    resp = LLMResponse(
        text="ok",
        input_tokens=1,
        output_tokens=1,
        latency_ms=1.0,
        cache_hit=False,
    )
    for model in (cost, ethics, evaluation, contrast, golden, req, resp):
        rebuilt = type(model).model_validate_json(model.model_dump_json())
        assert rebuilt == model
    assert ethics.schema_version == SCHEMA_VERSION
    assert evaluation.schema_version == SCHEMA_VERSION
    assert golden.schema_version == SCHEMA_VERSION
    with pytest.raises(ValidationError):
        CostLogRow(
            run_id="r",
            tick=0,
            agent_id="agent_0",
            model_id="mock-llm-v1",
            prompt_version="v1",
            input_tokens=-1,
            output_tokens=0,
            latency_ms=0.0,
            cost_usd=0.0,
            cost_per_run=0.0,
            cost_per_agent_tick=0.0,
            cache_hit=False,
        )
    with pytest.raises(ValidationError):
        GoldenTrajectoryRecord(
            trajectory_id="t0",
            ground_truth_phase="unknown_phase",  # type: ignore[arg-type]
            snapshots=[],
        )


def test_no_dt_on_any_contract_model_fields() -> None:
    models = [
        SimulationConfig,
        ExperimentConfig,
        AgentState,
        Perception,
        ExperienceRecord,
        MemoryContext,
        ActionResult,
        BehavioralSnapshot,
        WorldDelta,
        EvaluationReport,
    ]
    for model in models:
        assert "dt" not in model.model_fields


def test_core_protocol_method_signatures() -> None:
    assert callable(core_protocols.MemoryEngine.retrieve)
    assert callable(core_protocols.MemoryEngine.store)
    assert callable(core_protocols.PolicyEngine.propose)
    assert not hasattr(core_protocols.PolicyEngine, "propose_batch")
    assert callable(core_protocols.BehaviorObserver.observe)
    assert callable(core_protocols.TopologyEngine.get_adjacency_list)
    assert callable(core_protocols.MetricsEmitter.emit)
    assert not hasattr(core_protocols, "EnvironmentAdapter")


def test_environment_adapter_is_sole_authoritative_definition() -> None:
    required = {
        "initialize",
        "collect_perceptions",
        "validate_action",
        "execute_actions",
        "get_agent_states",
        "step_world",
        "snapshot_state",
    }
    annotated = set(getattr(EnvironmentAdapter, "__annotations__", {}))
    members = {
        name
        for name, _ in inspect.getmembers(EnvironmentAdapter, predicate=callable)
        if not name.startswith("_")
    }
    assert required <= (members | annotated | set(dir(EnvironmentAdapter)))


def test_core_does_not_import_environments() -> None:
    """Library core may import only ``environments.base`` (from ``engine.py``).

    ``controller.py`` is the Phase 8 composition edge and may wire concretes.
    """
    core_dir = SRC / "core"
    for path in core_dir.glob("*.py"):
        if path.name == "controller.py":
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            modules: list[str] = []
            if isinstance(node, ast.Import):
                modules = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                modules = [node.module]
            for mod in modules:
                if not mod.startswith("environments"):
                    continue
                assert path.name == "engine.py", path
                assert mod == "environments.base", (path, mod)


def test_protocols_module_source_has_no_environment_adapter_class() -> None:
    source = (SRC / "core" / "protocols.py").read_text(encoding="utf-8")
    assert "class EnvironmentAdapter" not in source
    assert "environments.base.EnvironmentAdapter" in source


def test_ledger_purity_ignores_experiment_condition_fields() -> None:
    """Matched-seed invariant: stream seeds depend only on run_seed (+ name)."""
    from core.ledger import derive_all, derive_stream_seed

    a = ExperimentConfig(
        experiment_id="cond_a",
        memory_type="fifo",
        policy_type="mock_llm",
        topology="complete",
        population_size=5,
        run_seeds=[42],
        model_id="mock-llm-v1",
        prompt_version="v1",
        embedding_model_id="mock-emb-v1",
        embedding_dimensions=8,
    )
    b = ExperimentConfig(
        experiment_id="cond_b",
        memory_type="null",
        policy_type="level0_baseline",
        topology="erdos_renyi",
        population_size=30,
        run_seeds=[42],
        model_id="mock-llm-v1",
        prompt_version="v9",
        embedding_model_id="mock-emb-v1",
        embedding_dimensions=16,
        demographic_persona_attributes=["age_band"],
    )
    assert a.run_seeds[0] == b.run_seeds[0] == 42
    assert derive_all(a.run_seeds[0]) == derive_all(b.run_seeds[0])
    seeds = derive_all(42)
    assert set(seeds) == {
        "environment_rng",
        "conflict_resolution_rng",
        "agent_initialization_rng",
        "mock_llm_rng",
    }
    for name, value in seeds.items():
        assert derive_stream_seed(42, name) == value
    assert derive_all(42) != derive_all(43)


def test_ledger_unknown_stream_raises_and_child_name_api() -> None:
    import ast

    from core.ledger import (
        UnknownStreamError,
        derive,
        derive_stream_seed,
        registered_stream_names,
    )

    with pytest.raises(UnknownStreamError):
        derive_stream_seed(1, "not_a_real_stream")
    with pytest.raises(UnknownStreamError):
        derive(1, "environment_rng:hitchhike")
    child = "agent_initialization_rng:placement"
    assert child in registered_stream_names()
    rng = derive(7, child)
    assert rng.random() == derive(7, child).random()

    # Acceptance: seed derivation must not call random.random().
    tree = ast.parse((SRC / "core" / "ledger.py").read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if isinstance(func, ast.Attribute) and func.attr == "random":
            if isinstance(func.value, ast.Name) and func.value.id == "random":
                pytest.fail("ledger seed derivation must not call random.random()")
            if isinstance(func.value, ast.Attribute) and func.value.attr == "random":
                pytest.fail("ledger seed derivation must not call random.random()")


def test_engine_depends_on_adapter_protocol_not_concretes() -> None:
    """Phase 5 decoupling: engine imports ``environments.base`` only."""
    engine_path = SRC / "core" / "engine.py"
    assert engine_path.is_file()
    source = engine_path.read_text(encoding="utf-8")
    assert "from environments.base import EnvironmentAdapter" in source
    assert "grid_adapter" not in source
    assert "graph_adapter" not in source
    assert "mock_env" not in source
    assert "modules.memory" not in source
    assert "modules.planning" not in source
    assert "modules.behavior" not in source
    assert "modules.evaluation" not in source


def test_graph_move_encoding_and_non_adjacent_rejection() -> None:
    """CONTRACTS.md §20.3 — graph moves are (node_id, 0) + topology adjacency."""
    from core.ledger import derive
    from environments.adapters import GraphWorldAdapter
    from environments.topology import RingLatticeTopology

    ids = ["a", "b", "c", "d"]
    topology = RingLatticeTopology(
        ids,
        derive(9, "agent_initialization_rng"),
        TopologyParams(ring_k=2),
    )
    adapter = GraphWorldAdapter(topology)
    states = adapter.initialize(ids, derive(9, "environment_rng"))
    for index, agent_id in enumerate(sorted(ids)):
        assert states[agent_id].position == (index, 0)

    # a at node 0; non-adjacent node 2 must never silently succeed.
    decision = adapter.validate_action(
        MoveAction(agent_id="a", target_position=(2, 0)),
        states["a"],
    )
    assert decision.accepted is False
    assert decision.failure_reason == FailureReason.ENVIRONMENT_REJECTION

    results = adapter.execute_actions(
        [
            PendingExecution(
                proposed_action=MoveAction(agent_id="a", target_position=(2, 0)),
                action_origin="policy",
            )
        ],
        tick=0,
    )
    assert results["a"].success is False
    assert results["a"].failure_reason == FailureReason.ENVIRONMENT_REJECTION
    assert results["a"].executed_action is None
    assert adapter.get_agent_states()["a"].position == (0, 0)


# ---------------------------------------------------------------------------
# Phase 8 — MockLLM double-run determinism smoke (controller composition)
# ---------------------------------------------------------------------------


def _strip_volatile_event(row: dict) -> dict:
    """Drop wall-clock / identity fields excluded from bit-for-bit compare."""
    out = dict(row)
    out.pop("causal_trace_id", None)
    out.pop("duration_ms", None)
    payload = out.get("payload")
    if isinstance(payload, dict):
        cleaned = dict(payload)
        cleaned.pop("duration_ms", None)
        out["payload"] = cleaned
    # run_id embeds a UTC timestamp; compare only the experiment suffix.
    run_id = out.get("run_id")
    if isinstance(run_id, str) and "_" in run_id:
        parts = run_id.split("_", 1)
        out["run_id"] = parts[1] if len(parts) == 2 else run_id
    return out


def _normalize_jsonl(path: Path) -> list[dict]:
    import json

    rows: list[dict] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        rows.append(_strip_volatile_event(json.loads(line)))
    return rows


def _normalize_cost_csv(path: Path) -> list[dict]:
    import csv

    with path.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        rows: list[dict] = []
        for row in reader:
            cleaned = dict(row)
            # Only latency is wall-clock volatile among cost fields.
            cleaned.pop("latency_ms", None)
            run_id = cleaned.get("run_id", "")
            if "_" in run_id:
                cleaned["run_id"] = run_id.split("_", 1)[1]
            rows.append(cleaned)
        return rows


def _normalize_run_manifest(path: Path) -> dict:
    import json

    data = json.loads(path.read_text(encoding="utf-8"))
    for key in ("git_sha", "started_at_utc", "ended_at_utc", "run_id"):
        data.pop(key, None)
    return data


def test_double_run_mock_llm_determinism_smoke(tmp_path: Path) -> None:
    """Identical seed + frozen configs + MockLLM ⇒ matching scientific payloads.

    Excludes timestamps, git SHA, run_id timestamp portion, duration_ms, and
    cost latencies (CONTRACTS.md §8 / IMPLEMENTATION_PLAN Phase 8).
    ``cost_logs.csv`` row order and ``cost_per_run`` must match without sorting
    or dropping cumulative fields.
    """
    from core.controller import ExperimentController

    sim = load_simulation_config(CONFIGS / "default_simulation.yaml")
    exp = load_experiment_config(CONFIGS / "default_experiment.yaml")
    # Keep smoke sizes but shorten wall time in CI.
    sim_data = sim.model_dump()
    sim_data["max_ticks"] = 2
    sim = SimulationConfig.model_validate(sim_data)
    exp_data = exp.model_dump()
    exp_data["population_size"] = 3
    exp_data["run_seeds"] = [42]
    exp = ExperimentConfig.model_validate(exp_data)

    dirs: list[Path] = []
    for label in ("a", "b"):
        controller = ExperimentController(
            sim,
            exp,
            runs_root=tmp_path / label,
            repo_root=ROOT,
        )
        dirs.extend(controller.run())

    left, right = dirs
    assert _normalize_jsonl(left / "behavior.jsonl") == _normalize_jsonl(
        right / "behavior.jsonl"
    )
    assert _normalize_jsonl(left / "events.jsonl") == _normalize_jsonl(
        right / "events.jsonl"
    )
    left_cost = _normalize_cost_csv(left / "cost_logs.csv")
    right_cost = _normalize_cost_csv(right / "cost_logs.csv")
    assert left_cost == right_cost
    # Scientific ordering: (tick, agent_id) ascending; cost_per_run present.
    assert all("cost_per_run" in row for row in left_cost)
    ticks_agents = [(int(r["tick"]), r["agent_id"]) for r in left_cost]
    assert ticks_agents == sorted(ticks_agents)
    assert _normalize_run_manifest(left / "run_manifest.json") == _normalize_run_manifest(
        right / "run_manifest.json"
    )


def test_double_run_determinism_distinct_from_scientific_regression() -> None:
    """Double-run bit-stability is not the golden scientific regression suite."""
    assert (ROOT / "tests" / "test_scientific_regression.py").is_file()
    assert (ROOT / "tests" / "test_contracts.py").is_file()

