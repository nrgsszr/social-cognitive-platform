"""Shared data contracts. Components exchange data, never environment handles."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from core.cognitive_config import ActionName, ArchitectureName
from core.social_schemas import SocialAction


class CognitiveModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class MemoryItem(CognitiveModel):
    memory_id: str
    agent_id: str
    tick: int
    text: str
    kind: Literal["observation", "outcome", "legacy"] = "observation"
    post_id: str | None = None
    author_id: str | None = None
    evidence_ids: tuple[str, ...] = ()


class Belief(CognitiveModel):
    belief_id: str
    text: str
    source: Literal["scenario", "observation", "memory", "execution"]
    source_id: str
    confidence: float = Field(ge=0, le=1)
    updated_tick: int
    author_id: str | None = None
    stance: float | None = Field(default=None, ge=-1, le=1)
    # Confidence describes an attributed claim, never a guarantee of external truth.


class GoalStep(CognitiveModel):
    step_id: str
    description: str
    action_types: tuple[ActionName, ...]
    completed: bool = False
    evidence_ids: tuple[str, ...] = ()


class Goal(CognitiveModel):
    goal_id: str
    kind: Literal["start_discussion", "exchange_views", "share_information", "acknowledge", "wait"]
    description: str
    topic: str
    created_tick: int
    max_steps: int = Field(ge=1)
    attempts: int = Field(default=0, ge=0)
    status: Literal["active", "completed", "expired"] = "active"
    plan: tuple[GoalStep, ...]
    finished_tick: int | None = None
    completion_reason: str | None = None

    @property
    def current_step(self) -> GoalStep | None:
        return next((step for step in self.plan if not step.completed), None)

    @property
    def progress(self) -> float:
        return sum(step.completed for step in self.plan) / len(self.plan) if self.plan else 0.0

    @model_validator(mode="after")
    def valid_progress(self) -> Goal:
        if not self.plan or len(self.plan) > self.max_steps:
            raise ValueError("goal plan must be nonempty and fit its step budget")
        if self.attempts > self.max_steps:
            raise ValueError("goal attempts cannot exceed its budget")
        if len({step.step_id for step in self.plan}) != len(self.plan):
            raise ValueError("goal step IDs must be unique")
        pending_seen = False
        for step in self.plan:
            if not step.action_types:
                raise ValueError("every goal step requires at least one action type")
            if step.completed and (pending_seen or not step.evidence_ids):
                raise ValueError("goal steps require evidence and must complete in order")
            pending_seen = pending_seen or not step.completed
        if self.status == "completed" and not all(s.completed for s in self.plan):
            raise ValueError("completed goals require evidence for every plan step")
        if self.status == "active" and self.attempts >= self.max_steps:
            raise ValueError("an active goal must have remaining budget")
        if self.status == "expired" and self.attempts != self.max_steps:
            raise ValueError("expired goals must have exhausted their budget")
        return self


class ExecutedDecision(CognitiveModel):
    tick: int
    action_type: ActionName
    target_post_id: str | None = None
    target_agent_id: str | None = None
    success: bool
    event_ids: tuple[str, ...] = ()


class CognitiveState(CognitiveModel):
    agent_id: str
    topic: str
    profile: dict[str, str] = Field(default_factory=dict)
    interests: tuple[str, ...] = ()
    forbidden_actions: tuple[ActionName, ...] = ()
    stance: float = Field(default=0, ge=-1, le=1)
    uncertainty: float = Field(default=0.8, ge=0, le=1)
    beliefs: tuple[Belief, ...] = ()
    current_goal: Goal | None = None
    goal_history: tuple[Goal, ...] = ()
    goal_counter: int = 0
    decision_count: int = 0
    consecutive_failures: int = 0
    architecture: ArchitectureName | None = None
    architecture_dwell: int = 0
    last_updated_tick: int = -1
    action_history: tuple[ExecutedDecision, ...] = ()


class ActionOption(CognitiveModel):
    option_id: str
    action: SocialAction
    target_post_id: str | None = None


class ArchitectureSelection(CognitiveModel):
    architecture: ArchitectureName
    previous: ArchitectureName | None
    switched: bool
    reason: str  # A public rule label, not hidden chain-of-thought.
    signals: dict[str, float] = Field(default_factory=dict)


class ArchitectureResult(CognitiveModel):
    action: SocialAction
    scores: dict[str, float]
    selected_option_id: str
    stages: tuple[str, ...]
    branch_choices: dict[str, str] = Field(default_factory=dict)
    branch_conflict: bool = False
    feedback_passes: int = 0
    review_issues: tuple[str, ...] = ()
    component_calls: int = 0
