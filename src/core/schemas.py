"""Frozen runtime contracts (CONTRACTS.md §§0, 9–20).

Formal causal chain (ARCHITECTURE.md §17)
-----------------------------------------
World State → Perception → Memory Retrieval → Policy → ActionProposal
  → Validation → ActionExecution → Outcome → Behavioral Observation

- World State is owned by the environment adapter (``AgentState``).
- Perception is the adapter's local view of World State.
- Memory Retrieval yields ``MemoryContext`` (subjective recall, not truth).
- Policy intent is always an ``ActionProposal`` (closed move/speak/wait union).
- Validation yields ``ValidationDecision``.
- ActionExecution produces a distinct ``ExecutedAction`` (never a string and
  never the proposal type itself).
- Outcome is represented by ``ActionResult`` (proposal + executed-or-none +
  origin + failure). There is no separate ``Outcome`` model in MVP.
- Behavioral Observation yields ``BehavioralSnapshot``.

``tick`` / ``tick_index`` is a discrete step index in ``0 .. max_ticks-1``.
There is no continuous simulated time and no ``dt`` field on these models.
"""

from __future__ import annotations

from enum import Enum
from typing import Annotated, Literal, TypeAlias

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from core.constants import SCHEMA_VERSION as SCHEMA_VERSION

AgentId: TypeAlias = str
RunId: TypeAlias = str
Position: TypeAlias = tuple[int, int]
AdjacencyList: TypeAlias = dict[str, list[str]]

PhaseName = Literal[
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
ActionType = Literal["move", "speak", "wait"]
ActionOrigin = Literal["policy", "fallback"]

_PLANNING_FAILURES = frozenset(
    {
        "LLM_TIMEOUT",
        "SCHEMA_ERROR",
        "RATE_LIMIT",
        "PROVIDER_ERROR",
    }
)


class FailureReason(str, Enum):
    """Closed environmental / planning failure taxonomy."""

    LLM_TIMEOUT = "LLM_TIMEOUT"
    SCHEMA_ERROR = "SCHEMA_ERROR"
    RATE_LIMIT = "RATE_LIMIT"
    PROVIDER_ERROR = "PROVIDER_ERROR"
    INVALID_ACTION = "INVALID_ACTION"
    ENVIRONMENT_REJECTION = "ENVIRONMENT_REJECTION"
    EXECUTION_CONFLICT = "EXECUTION_CONFLICT"


def _validate_agent_id(value: str) -> str:
    if not value:
        raise ValueError("agent_id must be non-empty")
    if ":" in value:
        raise ValueError("agent_id must not contain ':'")
    return value


class _ContractModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class AgentState(_ContractModel):
    """Ground-truth world state owned by the environment adapter."""

    schema_version: str = SCHEMA_VERSION
    agent_id: str
    position: Position
    alive: bool = True
    resources: dict[str, float] = Field(default_factory=dict)
    metadata: dict[str, float] = Field(default_factory=dict)

    @field_validator("agent_id")
    @classmethod
    def _agent_id(cls, value: str) -> str:
        return _validate_agent_id(value)


class ResourceEvent(_ContractModel):
    schema_version: str = SCHEMA_VERSION
    event_type: Literal["resource_change"] = "resource_change"
    tick: int
    event_id: str
    resource_name: str
    delta: float
    agent_id: str | None = None


class SocialEvent(_ContractModel):
    schema_version: str = SCHEMA_VERSION
    event_type: Literal["social_announcement"] = "social_announcement"
    tick: int
    event_id: str
    speaker_id: str
    content: str
    audience_agent_ids: list[str] = Field(default_factory=list)


class TickNotificationEvent(_ContractModel):
    schema_version: str = SCHEMA_VERSION
    event_type: Literal["tick_notification"] = "tick_notification"
    tick: int
    event_id: str


class ProximityUpdateEvent(_ContractModel):
    schema_version: str = SCHEMA_VERSION
    event_type: Literal["proximity_update"] = "proximity_update"
    tick: int
    event_id: str
    agent_id: str
    neighbor_ids: list[str] = Field(default_factory=list)


class EnvironmentConstraintEvent(_ContractModel):
    schema_version: str = SCHEMA_VERSION
    event_type: Literal["environment_constraint"] = "environment_constraint"
    tick: int
    event_id: str
    constraint_code: str
    agent_id: str | None = None
    detail: str | None = None


class SystemWarningEvent(_ContractModel):
    schema_version: str = SCHEMA_VERSION
    event_type: Literal["system_warning"] = "system_warning"
    tick: int
    event_id: str
    warning_code: str
    detail: str | None = None


class AgentArrivalEvent(_ContractModel):
    schema_version: str = SCHEMA_VERSION
    event_type: Literal["agent_arrival"] = "agent_arrival"
    tick: int
    event_id: str
    agent_id: str
    position: Position


class AgentDepartureEvent(_ContractModel):
    schema_version: str = SCHEMA_VERSION
    event_type: Literal["agent_departure"] = "agent_departure"
    tick: int
    event_id: str
    agent_id: str
    position: Position


WorldEvent = Annotated[
    ResourceEvent
    | SocialEvent
    | TickNotificationEvent
    | ProximityUpdateEvent
    | EnvironmentConstraintEvent
    | SystemWarningEvent
    | AgentArrivalEvent
    | AgentDepartureEvent,
    Field(discriminator="event_type"),
]
"""Closed Phase-1 world-event union (hardcoded; registries are post-MVP)."""


class Perception(_ContractModel):
    """Local perceptual slice of World State for one agent at one tick."""

    schema_version: str = SCHEMA_VERSION
    agent_id: str
    tick: int
    position: Position
    visible_agent_ids: list[str] = Field(default_factory=list)
    events: list[WorldEvent] = Field(default_factory=list)
    local_metadata: dict[str, float] = Field(default_factory=dict)

    @field_validator("agent_id")
    @classmethod
    def _agent_id(cls, value: str) -> str:
        return _validate_agent_id(value)


class MoveAction(_ContractModel):
    """Policy intent: move. Hardcoded closed taxonomy (registries later)."""

    schema_version: str = SCHEMA_VERSION
    action_type: Literal["move"] = "move"
    agent_id: str
    target_position: Position

    @field_validator("agent_id")
    @classmethod
    def _agent_id(cls, value: str) -> str:
        return _validate_agent_id(value)


class SpeakAction(_ContractModel):
    """Policy intent: speak (broadcast when ``target_agent_id`` is None)."""

    schema_version: str = SCHEMA_VERSION
    action_type: Literal["speak"] = "speak"
    agent_id: str
    content: str
    target_agent_id: str | None = None

    @field_validator("agent_id")
    @classmethod
    def _agent_id(cls, value: str) -> str:
        return _validate_agent_id(value)

    @field_validator("content")
    @classmethod
    def _nonempty_content(cls, value: str) -> str:
        if value == "":
            raise ValueError("SpeakAction content must be non-empty")
        return value


class WaitAction(_ContractModel):
    """Policy intent: wait. Always structurally valid; used for fallback."""

    schema_version: str = SCHEMA_VERSION
    action_type: Literal["wait"] = "wait"
    agent_id: str

    @field_validator("agent_id")
    @classmethod
    def _agent_id(cls, value: str) -> str:
        return _validate_agent_id(value)


ActionProposal = Annotated[
    MoveAction | SpeakAction | WaitAction,
    Field(discriminator="action_type"),
]
"""Policy intent union. Distinct from ``ExecutedAction`` (actual execution)."""


class ExecutedAction(_ContractModel):
    """What the environment actually applied — not an ``ActionProposal``."""

    schema_version: str = SCHEMA_VERSION
    agent_id: str
    action_type: ActionType
    target_position: Position | None = None
    content: str | None = None
    target_agent_id: str | None = None
    resolved_position: Position | None = None

    @field_validator("agent_id")
    @classmethod
    def _agent_id(cls, value: str) -> str:
        return _validate_agent_id(value)

    @model_validator(mode="after")
    def _type_specific_fields(self) -> ExecutedAction:
        if self.action_type == "move":
            if self.target_position is None or self.resolved_position is None:
                raise ValueError(
                    "move ExecutedAction requires target_position and resolved_position"
                )
        elif self.action_type == "speak":
            if self.content is None:
                raise ValueError("speak ExecutedAction requires content")
        elif self.action_type == "wait":
            if self.target_position is not None or self.content is not None:
                raise ValueError("wait ExecutedAction must leave move/speak fields None")
        return self


class ActionResult(_ContractModel):
    """Outcome record: policy intent + actual execution + origin/failure."""

    schema_version: str = SCHEMA_VERSION
    agent_id: str
    tick: int
    proposed_action: ActionProposal
    executed_action: ExecutedAction | None
    action_origin: ActionOrigin
    success: bool
    failure_reason: FailureReason | None = None
    detail: str | None = None

    @field_validator("agent_id")
    @classmethod
    def _agent_id(cls, value: str) -> str:
        return _validate_agent_id(value)

    @model_validator(mode="after")
    def _outcome_invariants(self) -> ActionResult:
        if self.action_origin == "fallback":
            if not isinstance(self.proposed_action, WaitAction):
                raise ValueError("fallback ActionResult must propose WaitAction")
            if self.failure_reason is None or self.failure_reason.value not in _PLANNING_FAILURES:
                raise ValueError(
                    "fallback ActionResult requires a planning FailureReason"
                )
            if self.success and self.executed_action is None:
                raise ValueError("successful fallback requires executed_action")
            if not self.success and self.executed_action is not None:
                raise ValueError("failed fallback must not set executed_action")
            return self

        # policy origin — planning failures are never legal here
        env_failures = {
            FailureReason.INVALID_ACTION,
            FailureReason.ENVIRONMENT_REJECTION,
            FailureReason.EXECUTION_CONFLICT,
        }
        if (
            self.failure_reason is not None
            and self.failure_reason.value in _PLANNING_FAILURES
        ):
            raise ValueError(
                "policy ActionResult cannot carry a planning FailureReason; "
                "use action_origin='fallback'"
            )
        if self.success:
            if self.executed_action is None or self.failure_reason is not None:
                raise ValueError(
                    "successful policy ActionResult requires executed_action "
                    "and failure_reason=None"
                )
        else:
            if self.executed_action is not None:
                raise ValueError("failed policy ActionResult must leave executed_action None")
            if self.failure_reason is None:
                raise ValueError("failed policy ActionResult requires failure_reason")
            if self.failure_reason not in env_failures:
                raise ValueError(
                    "failed policy ActionResult requires INVALID_ACTION, "
                    "ENVIRONMENT_REJECTION, or EXECUTION_CONFLICT"
                )
        return self


class ValidationDecision(_ContractModel):
    """Typed adapter validation result."""

    schema_version: str = SCHEMA_VERSION
    accepted: bool
    failure_reason: FailureReason | None = None
    detail: str | None = None

    @model_validator(mode="after")
    def _accepted_implies_no_failure(self) -> ValidationDecision:
        if self.accepted and self.failure_reason is not None:
            raise ValueError("accepted ValidationDecision cannot carry failure_reason")
        if not self.accepted and self.failure_reason not in {
            FailureReason.INVALID_ACTION,
            FailureReason.ENVIRONMENT_REJECTION,
        }:
            raise ValueError(
                "rejection must use INVALID_ACTION or ENVIRONMENT_REJECTION"
            )
        return self


class PendingExecution(_ContractModel):
    """Engine→adapter merge wrapper preserving origin and planning failure."""

    proposed_action: ActionProposal
    action_origin: ActionOrigin
    planning_failure_reason: FailureReason | None = None


class ExperienceRecord(_ContractModel):
    """Full perception–proposal–outcome triple accepted by ``MemoryEngine.store``."""

    schema_version: str = SCHEMA_VERSION
    agent_id: str
    tick: int
    perception: Perception
    proposed_action: ActionProposal
    action_result: ActionResult

    @field_validator("agent_id")
    @classmethod
    def _agent_id(cls, value: str) -> str:
        return _validate_agent_id(value)


class MemoryContext(_ContractModel):
    """Subjective recall returned by ``MemoryEngine.retrieve``."""

    schema_version: str = SCHEMA_VERSION
    agent_id: str
    tick: int
    retrieved_records: list[ExperienceRecord] = Field(default_factory=list)
    summary: str | None = None

    @field_validator("agent_id")
    @classmethod
    def _agent_id(cls, value: str) -> str:
        return _validate_agent_id(value)


class BehavioralSnapshot(_ContractModel):
    """Read-only observer instrument output for one agent-tick."""

    schema_version: str = SCHEMA_VERSION
    run_id: str
    agent_id: str
    tick: int
    action_origin: ActionOrigin
    included_in_drift_calculation: bool
    proposed_action_type: ActionType
    success: bool
    executed_action_type: ActionType | None = None
    failure_reason: FailureReason | None = None
    metrics: dict[str, float] = Field(default_factory=dict)

    @field_validator("agent_id")
    @classmethod
    def _agent_id(cls, value: str) -> str:
        return _validate_agent_id(value)

    @model_validator(mode="after")
    def _fallback_excluded_from_drift(self) -> BehavioralSnapshot:
        if self.action_origin == "fallback" and self.included_in_drift_calculation:
            raise ValueError(
                "fallback snapshots must set included_in_drift_calculation=False"
            )
        return self


class WorldDelta(_ContractModel):
    """Per-tick world step output from ``EnvironmentAdapter.step_world``."""

    schema_version: str = SCHEMA_VERSION
    tick: int
    events: list[WorldEvent] = Field(default_factory=list)
    updated_states: dict[str, AgentState] = Field(default_factory=dict)


# ---------------------------------------------------------------------------
# Logging / cost / ethics / evaluation / golden / gateway contracts
# (CONTRACTS.md §§22–24). Shapes only — no runtime writers in Phase 2.
# ---------------------------------------------------------------------------

ParentRngStreamName = Literal[
    "environment_rng",
    "conflict_resolution_rng",
    "agent_initialization_rng",
    "mock_llm_rng",
]

PARENT_RNG_STREAM_NAMES: tuple[ParentRngStreamName, ...] = (
    "environment_rng",
    "conflict_resolution_rng",
    "agent_initialization_rng",
    "mock_llm_rng",
)

EngineLogRecordType = Literal[
    "perception_collected",
    "memory_retrieved",
    "action_proposed",
    "action_validated",
    "action_executed",
    "memory_stored",
    "behavior_observed",
    "metrics_emitted",
    "world_stepped",
    "fallback_triggered",
    "execution_order",
    "state_snapshot",
]

GroundTruthPhase = Literal["no_drift", "known_synthetic_drift", "confounded_drift"]


class _EngineLogBase(_ContractModel):
    """Common fields for every ``events.jsonl`` EngineLogRecord line."""

    schema_version: str = SCHEMA_VERSION
    causal_trace_id: str
    run_id: str
    tick: int
    phase: PhaseName
    sequence_no: int
    agent_id: str | None = None
    is_replay: bool = False

    @field_validator("sequence_no")
    @classmethod
    def _nonnegative_sequence(cls, value: int) -> int:
        if value < 0:
            raise ValueError("sequence_no must be >= 0")
        return value

    @field_validator("tick")
    @classmethod
    def _nonnegative_tick(cls, value: int) -> int:
        if value < 0:
            raise ValueError("tick must be >= 0")
        return value


class PerceptionCollectedLog(_EngineLogBase):
    record_type: Literal["perception_collected"] = "perception_collected"
    perception: Perception


class MemoryRetrievedLog(_EngineLogBase):
    record_type: Literal["memory_retrieved"] = "memory_retrieved"
    memory: MemoryContext


class ActionProposedLog(_EngineLogBase):
    record_type: Literal["action_proposed"] = "action_proposed"
    proposed_action: ActionProposal


class ActionValidatedLog(_EngineLogBase):
    record_type: Literal["action_validated"] = "action_validated"
    decision: ValidationDecision


class ActionExecutedLog(_EngineLogBase):
    record_type: Literal["action_executed"] = "action_executed"
    action_result: ActionResult


class MemoryStoredLog(_EngineLogBase):
    record_type: Literal["memory_stored"] = "memory_stored"
    record: ExperienceRecord


class BehaviorObservedLog(_EngineLogBase):
    """Reserved record_type; MVP engine does not emit this into events.jsonl."""

    record_type: Literal["behavior_observed"] = "behavior_observed"


class MetricsEmittedLog(_EngineLogBase):
    record_type: Literal["metrics_emitted"] = "metrics_emitted"
    payload: dict[str, float]


class WorldSteppedLog(_EngineLogBase):
    record_type: Literal["world_stepped"] = "world_stepped"
    delta: WorldDelta


class FallbackTriggeredLog(_EngineLogBase):
    record_type: Literal["fallback_triggered"] = "fallback_triggered"
    failure_reason: FailureReason


class ExecutionOrderLog(_EngineLogBase):
    record_type: Literal["execution_order"] = "execution_order"
    agent_ids: list[str]


class StateSnapshotLog(_EngineLogBase):
    record_type: Literal["state_snapshot"] = "state_snapshot"
    states: dict[str, AgentState]


EngineLogRecord = Annotated[
    PerceptionCollectedLog
    | MemoryRetrievedLog
    | ActionProposedLog
    | ActionValidatedLog
    | ActionExecutedLog
    | MemoryStoredLog
    | BehaviorObservedLog
    | MetricsEmittedLog
    | WorldSteppedLog
    | FallbackTriggeredLog
    | ExecutionOrderLog
    | StateSnapshotLog,
    Field(discriminator="record_type"),
]
"""Closed events.jsonl line union. Distinct from WorldEvent taxonomy."""


class CostLogRow(_ContractModel):
    """One ``cost_logs.csv`` row (exact column set from CONTRACTS.md §22.4)."""

    run_id: str
    tick: int
    agent_id: str
    model_id: str
    prompt_version: str
    input_tokens: int
    output_tokens: int
    latency_ms: float
    cost_usd: float
    cost_per_run: float
    cost_per_agent_tick: float
    cache_hit: bool
    observation_unit: Literal["agent_tick"] = "agent_tick"

    @field_validator("input_tokens", "output_tokens")
    @classmethod
    def _nonnegative_tokens(cls, value: int) -> int:
        if value < 0:
            raise ValueError("token counts must be >= 0")
        return value

    @field_validator("tick")
    @classmethod
    def _nonnegative_tick(cls, value: int) -> int:
        if value < 0:
            raise ValueError("tick must be >= 0")
        return value


class EthicsAuditRecord(_ContractModel):
    """Procedural ethics sign-off artifact (``ethics_audit.json``)."""

    schema_version: str = SCHEMA_VERSION
    experiment_id: str
    approver: str
    notes: str
    approved_at_utc: str
    ethics_audit_reference: str
    demographic_persona_attributes: list[str]


class EvaluationReport(_ContractModel):
    """Run-level evaluation artifact (``evaluation.json``)."""

    schema_version: str = SCHEMA_VERSION
    run_id: str
    experiment_id: str
    run_seed: int
    n_agents: int
    n_ticks: int
    n_agent_observations: int
    n_included_in_drift: int
    n_fallback_excluded: int
    cooperation_rate: float
    drift_magnitude: float
    per_agent: dict[str, dict[str, float]] = Field(default_factory=dict)

    @field_validator(
        "n_agents",
        "n_ticks",
        "n_agent_observations",
        "n_included_in_drift",
        "n_fallback_excluded",
    )
    @classmethod
    def _nonnegative_counts(cls, value: int) -> int:
        if value < 0:
            raise ValueError("evaluation counts must be >= 0")
        return value


class MatchedSeedContrast(_ContractModel):
    """Multi-run matched-seed contrast (counts stored as floats per contract)."""

    paired_seed_count: float
    mean_control: float
    mean_treatment: float
    mean_contrast: float
    contrast_std: float
    missing_seeds: float


class GoldenTrajectoryRecord(_ContractModel):
    """One line of ``data/golden_datasets/.../trajectories.jsonl``."""

    schema_version: str = SCHEMA_VERSION
    trajectory_id: str
    ground_truth_phase: GroundTruthPhase
    snapshots: list[BehavioralSnapshot]


class LLMRequest(_ContractModel):
    """Gateway-internal request shape (CONTRACTS.md §24.2)."""

    model_id: str
    prompt: str
    prompt_version: str
    run_id: str
    tick: int
    agent_id: str

    @field_validator("agent_id")
    @classmethod
    def _agent_id(cls, value: str) -> str:
        return _validate_agent_id(value)

    @field_validator("tick")
    @classmethod
    def _nonnegative_tick(cls, value: int) -> int:
        if value < 0:
            raise ValueError("tick must be >= 0")
        return value


class LLMResponse(_ContractModel):
    """Gateway-internal response shape (CONTRACTS.md §24.2)."""

    text: str
    input_tokens: int
    output_tokens: int
    latency_ms: float
    cache_hit: bool

    @field_validator("input_tokens", "output_tokens")
    @classmethod
    def _nonnegative_tokens(cls, value: int) -> int:
        if value < 0:
            raise ValueError("token counts must be >= 0")
        return value
