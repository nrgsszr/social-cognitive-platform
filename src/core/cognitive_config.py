"""Validated configuration for the optional cognitive research path."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

ArchitectureName = Literal["pipeline", "parallel", "feedback", "hierarchical"]
ActionName = Literal[
    "create_post", "reply", "like_post", "repost", "quote_post", "follow", "unfollow", "no_op"
]


class CognitiveConfigModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class CognitiveArchitectureConfig(CognitiveConfigModel):
    enabled: bool = False  # Preserve the supplied V2 baseline unless explicitly enabled.
    type: ArchitectureName = "pipeline"
    mode: Literal["fixed", "dynamic"] = "fixed"
    allowed: tuple[ArchitectureName, ...] = ("pipeline", "parallel", "feedback", "hierarchical")
    min_dwell_steps: int = Field(default=2, ge=1)
    failure_threshold: int = Field(default=1, ge=1)
    uncertainty_threshold: float = Field(default=0.65, ge=0, le=1)
    feed_load_threshold: int = Field(default=6, ge=1)
    feedback_max_passes: int = Field(default=2, ge=1, le=10)

    @model_validator(mode="after")
    def valid_registry(self) -> CognitiveArchitectureConfig:
        if not self.allowed or len(set(self.allowed)) != len(self.allowed):
            raise ValueError("allowed architectures must be nonempty and unique")
        if self.type not in self.allowed:
            raise ValueError("initial architecture must be included in allowed")
        return self


class ProcessingConfig(CognitiveConfigModel):
    attention_limit: int = Field(default=5, ge=1, le=100)
    memory_limit: int = Field(default=8, ge=1, le=1000)
    memory_capacity: int = Field(default=128, ge=1, le=10000)
    belief_capacity: int = Field(default=64, ge=1, le=10000)
    goal_weight: float = Field(default=0.6, ge=0, le=1)
    relevance_weight: float = Field(default=0.25, ge=0, le=1)
    social_weight: float = Field(default=0.15, ge=0, le=1)

    @model_validator(mode="after")
    def weights(self) -> ProcessingConfig:
        if self.goal_weight + self.relevance_weight + self.social_weight <= 0:
            raise ValueError("at least one decision weight must be positive")
        return self


class GoalConfig(CognitiveConfigModel):
    max_steps_per_goal: int = Field(default=4, ge=1, le=1000)
    interaction_steps: int = Field(default=2, ge=1, le=20)
    max_goal_history: int = Field(default=100, ge=1, le=10000)
    step_budgets: dict[
        Literal["start_discussion", "exchange_views", "share_information", "acknowledge", "wait"],
        int,
    ] = Field(default_factory=dict)

    @model_validator(mode="after")
    def valid_budgets(self) -> GoalConfig:
        if any(not 1 <= value <= 1000 for value in self.step_budgets.values()):
            raise ValueError("every goal-specific step budget must be between 1 and 1000")
        return self


class InitialBeliefConfig(CognitiveConfigModel):
    text: str = Field(min_length=1)
    confidence: float = Field(default=0.5, ge=0, le=1)


class AgentCognitiveInitialConfig(CognitiveConfigModel):
    stance: float = Field(default=0.0, ge=-1, le=1)
    uncertainty: float = Field(default=0.8, ge=0, le=1)
    interests: tuple[str, ...] = ()
    forbidden_actions: tuple[ActionName, ...] = ()
    max_goal_steps: int | None = Field(default=None, ge=1, le=1000)
    beliefs: tuple[InitialBeliefConfig, ...] = ()


class BenchmarkConfig(CognitiveConfigModel):
    seeds: tuple[int, ...] = (11, 23, 37, 53, 71, 89)
    modes: tuple[Literal["pipeline", "parallel", "feedback", "hierarchical", "dynamic"], ...] = (
        "pipeline",
        "parallel",
        "feedback",
        "hierarchical",
        "dynamic",
    )

    @model_validator(mode="after")
    def unique_cases(self) -> BenchmarkConfig:
        if not self.seeds or len(set(self.seeds)) != len(self.seeds):
            raise ValueError("benchmark seeds must be nonempty and unique")
        if not self.modes or len(set(self.modes)) != len(self.modes):
            raise ValueError("benchmark modes must be nonempty and unique")
        return self
