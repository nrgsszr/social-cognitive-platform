"""Configuration and provenance manifest models (CONTRACTS.md §§1–8).

YAML is the only supported authoring surface for shipped defaults. Loaders
validate into immutable Pydantic v2 models. There is no ``dt`` field and
``max_ticks`` is run length in discrete ticks, never tick duration.
"""

from __future__ import annotations

from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from core.constants import SCHEMA_VERSION as SCHEMA_VERSION

ExecutionMode = Literal["exploration", "measurement"]
RunProfile = Literal["smoke", "experiment"]
MemoryType = Literal["null", "fifo", "vector"]
PolicyType = Literal["mock_llm", "level0_baseline"]
TopologyName = Literal["complete", "ring_lattice", "erdos_renyi", "small_world"]
FallbackAction = Literal["wait"]


class FallbackPolicyConfig(BaseModel):
    """Always-wait fallback boundary for planning failures."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    on_llm_timeout: FallbackAction = "wait"
    on_schema_error: FallbackAction = "wait"
    on_rate_limit: FallbackAction = "wait"
    on_provider_error: FallbackAction = "wait"


class LoggingConfig(BaseModel):
    """JSONL layout settings consumed by the logger / controller."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    log_dir: str = "runs"
    jsonl_enabled: bool = True
    events_filename: str = "events.jsonl"
    behavior_filename: str = "behavior.jsonl"

    @field_validator("events_filename", "behavior_filename")
    @classmethod
    def _require_jsonl_suffix(cls, value: str) -> str:
        if not value.endswith(".jsonl"):
            raise ValueError("logging filenames must use a .jsonl suffix")
        return value


class CostBudgetConfig(BaseModel):
    """Gateway spend controls. Default max spend is zero."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    max_auto_spend_usd: float = 0.0
    track_cost_per_run: bool = True
    track_cost_per_agent_tick: bool = True


class TopologyParams(BaseModel):
    """Constructor parameters for topology families."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    ring_k: int = 2
    erdos_renyi_p: float = 0.3
    small_world_k: int = 2
    small_world_p: float = 0.1

    @field_validator("ring_k", "small_world_k")
    @classmethod
    def _even_k_at_least_two(cls, value: int) -> int:
        if value < 2 or value % 2 != 0:
            raise ValueError("topology k parameters must be even and >= 2")
        return value

    @field_validator("erdos_renyi_p", "small_world_p")
    @classmethod
    def _probability_unit_interval(cls, value: float) -> float:
        if not 0.0 <= value <= 1.0:
            raise ValueError("topology probability parameters must be in [0, 1]")
        return value


class SimulationConfig(BaseModel):
    """Runtime controls for one engine run.

    ``max_ticks`` is the number of discrete ticks (``0 .. max_ticks-1``).
    It is not tick duration, simulated seconds, or wall-clock length.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: str = SCHEMA_VERSION
    max_ticks: int
    max_concurrency: int
    timeout_seconds: float
    taxonomy_version: str
    execution_mode: ExecutionMode
    run_profile: RunProfile = "smoke"
    fallback: FallbackPolicyConfig = Field(default_factory=FallbackPolicyConfig)
    logging: LoggingConfig = Field(default_factory=LoggingConfig)
    cost_budget: CostBudgetConfig = Field(default_factory=CostBudgetConfig)

    @field_validator("max_ticks", "max_concurrency")
    @classmethod
    def _positive_int(cls, value: int) -> int:
        if value < 1:
            raise ValueError("must be >= 1")
        return value

    @field_validator("timeout_seconds")
    @classmethod
    def _positive_timeout(cls, value: float) -> float:
        if value <= 0.0:
            raise ValueError("timeout_seconds must be > 0")
        return value


class ExperimentConfig(BaseModel):
    """Scientific design for one experiment condition."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: str = SCHEMA_VERSION
    experiment_id: str
    memory_type: MemoryType
    policy_type: PolicyType
    topology: TopologyName
    topology_params: TopologyParams = Field(default_factory=TopologyParams)
    population_size: int
    run_seeds: tuple[int, ...]
    model_id: str
    prompt_version: str
    embedding_model_id: str
    embedding_dimensions: int
    fifo_memory_capacity: int = 32
    demographic_persona_attributes: tuple[str, ...] = ()
    ethics_audit_approved: bool = False
    ethics_audit_reference: str | None = None

    @field_validator("population_size", "embedding_dimensions", "fifo_memory_capacity")
    @classmethod
    def _positive_sizes(cls, value: int) -> int:
        if value < 1:
            raise ValueError("must be >= 1")
        return value

    @field_validator("run_seeds", mode="before")
    @classmethod
    def _coerce_run_seeds(cls, value: object) -> object:
        if isinstance(value, list):
            return tuple(value)
        return value

    @field_validator("demographic_persona_attributes", mode="before")
    @classmethod
    def _coerce_demographics(cls, value: object) -> object:
        if value is None:
            return ()
        if isinstance(value, list):
            return tuple(value)
        return value

    @field_validator("run_seeds")
    @classmethod
    def _nonempty_seeds(cls, value: tuple[int, ...]) -> tuple[int, ...]:
        if not value:
            raise ValueError("run_seeds must be non-empty")
        return value

    @field_validator("experiment_id")
    @classmethod
    def _nonempty_experiment_id(cls, value: str) -> str:
        if not value:
            raise ValueError("experiment_id must be non-empty")
        return value

    def condition_key(self) -> str:
        """Matched-seed grouping key (CONTRACTS.md §7)."""
        return (
            f"{self.memory_type}|{self.policy_type}|{self.topology}|"
            f"{self.model_id}|{self.prompt_version}"
        )


class ExperimentManifest(BaseModel):
    """Dated snapshot of both configs for an experiment directory."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: str = SCHEMA_VERSION
    experiment_id: str
    created_at_utc: str
    experiment_config: ExperimentConfig
    simulation_config: SimulationConfig
    condition_key: str


class RunManifest(BaseModel):
    """Per-seed provenance record written by the controller (Phase 8)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: str = SCHEMA_VERSION
    taxonomy_version: str
    run_id: str
    experiment_id: str
    run_seed: int
    stream_seeds: dict[str, int]
    git_sha: str
    lockfile_sha256: str
    started_at_utc: str
    ended_at_utc: str | None = None
    model_id: str
    prompt_version: str
    prompt_template_sha256: str
    embedding_model_id: str
    embedding_dimensions: int
    max_concurrency: int
    timeout_seconds: float
    execution_mode: ExecutionMode
    population_size: int
    memory_type: str
    policy_type: str
    topology: str
    is_replay: bool = False

    @model_validator(mode="after")
    def _require_parent_stream_keys(self) -> RunManifest:
        required = {
            "environment_rng",
            "conflict_resolution_rng",
            "agent_initialization_rng",
            "mock_llm_rng",
        }
        keys = set(self.stream_seeds)
        missing = required - keys
        extra = keys - required
        if missing:
            raise ValueError(f"stream_seeds missing required keys: {sorted(missing)}")
        if extra:
            raise ValueError(f"stream_seeds has unexpected keys: {sorted(extra)}")
        return self


def load_simulation_config(path: str | Path) -> SimulationConfig:
    """Load and validate a ``SimulationConfig`` from YAML."""
    data = _load_yaml_mapping(path)
    return SimulationConfig.model_validate(data)


def load_experiment_config(path: str | Path) -> ExperimentConfig:
    """Load and validate an ``ExperimentConfig`` from YAML."""
    data = _load_yaml_mapping(path)
    return ExperimentConfig.model_validate(data)


def _load_yaml_mapping(path: str | Path) -> dict[str, object]:
    raw = Path(path).read_text(encoding="utf-8")
    loaded = yaml.safe_load(raw)
    if not isinstance(loaded, dict):
        raise TypeError(f"YAML root must be a mapping: {path}")
    return loaded
