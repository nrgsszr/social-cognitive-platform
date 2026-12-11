"""Typed Social Cognitive Platform V2 contracts."""

from __future__ import annotations

from typing import Annotated, Literal, TypeAlias

from pydantic import BaseModel, ConfigDict, Field, field_validator

AgentId: TypeAlias = str
SocialActionType = Literal[
    "create_post", "reply", "like_post", "repost", "quote_post", "follow", "unfollow", "no_op"
]


class SocialModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class SocialAgentState(SocialModel):
    agent_id: str
    active: bool = True
    profile_metadata: dict[str, str] = Field(default_factory=dict)


class FeedItem(SocialModel):
    post_id: str
    author_id: str
    content: str
    created_tick: int
    reply_to: str | None = None
    quote_of: str | None = None
    repost_of: str | None = None
    like_count: int = 0
    repost_count: int = 0
    reply_count: int = 0


class SocialPerception(SocialModel):
    agent_id: str
    tick: int
    topic_context: str | None = None
    feed_items: list[FeedItem] = Field(default_factory=list)
    notifications: list[str] = Field(default_factory=list)
    relevant_event_ids: list[str] = Field(default_factory=list)


class _Action(SocialModel):
    agent_id: str

    @field_validator("agent_id")
    @classmethod
    def valid_agent(cls, v: str) -> str:
        if not v or ":" in v:
            raise ValueError("invalid agent_id")
        return v


class CreatePostAction(_Action):
    action_type: Literal["create_post"] = "create_post"
    content: str


class ReplyAction(_Action):
    action_type: Literal["reply"] = "reply"
    target_post_id: str
    content: str


class LikePostAction(_Action):
    action_type: Literal["like_post"] = "like_post"
    target_post_id: str


class RepostAction(_Action):
    action_type: Literal["repost"] = "repost"
    target_post_id: str


class QuotePostAction(_Action):
    action_type: Literal["quote_post"] = "quote_post"
    target_post_id: str
    content: str


class FollowAction(_Action):
    action_type: Literal["follow"] = "follow"
    target_agent_id: str


class UnfollowAction(_Action):
    action_type: Literal["unfollow"] = "unfollow"
    target_agent_id: str


class NoOpAction(_Action):
    action_type: Literal["no_op"] = "no_op"


SocialAction = Annotated[
    CreatePostAction
    | ReplyAction
    | LikePostAction
    | RepostAction
    | QuotePostAction
    | FollowAction
    | UnfollowAction
    | NoOpAction,
    Field(discriminator="action_type"),
]


class ActionValidation(SocialModel):
    accepted: bool
    reason: str | None = None


class _Event(SocialModel):
    event_id: str
    tick: int
    agent_id: str


class PostCreatedEvent(_Event):
    event_type: Literal["post_created"] = "post_created"
    post_id: str
    content: str


class ReplyCreatedEvent(_Event):
    event_type: Literal["reply_created"] = "reply_created"
    post_id: str
    target_post_id: str
    content: str


class PostLikedEvent(_Event):
    event_type: Literal["post_liked"] = "post_liked"
    target_post_id: str


class PostRepostedEvent(_Event):
    event_type: Literal["post_reposted"] = "post_reposted"
    post_id: str
    target_post_id: str


class QuotePostCreatedEvent(_Event):
    event_type: Literal["quote_post_created"] = "quote_post_created"
    post_id: str
    target_post_id: str
    content: str


class FollowCreatedEvent(_Event):
    event_type: Literal["follow_created"] = "follow_created"
    target_agent_id: str


class FollowRemovedEvent(_Event):
    event_type: Literal["follow_removed"] = "follow_removed"
    target_agent_id: str


SocialEvent = Annotated[
    PostCreatedEvent
    | ReplyCreatedEvent
    | PostLikedEvent
    | PostRepostedEvent
    | QuotePostCreatedEvent
    | FollowCreatedEvent
    | FollowRemovedEvent,
    Field(discriminator="event_type"),
]


class SocialActionResult(SocialModel):
    tick: int
    action: SocialAction
    success: bool
    validation: ActionValidation
    events: list[SocialEvent] = Field(default_factory=list)


class CognitiveTrace(SocialModel):
    agent_id: str
    tick: int
    available_feed_item_ids: list[str] = Field(default_factory=list)
    attended_item_ids: list[str] = Field(default_factory=list)
    valuation_scores: dict[str, float] = Field(default_factory=dict)
    decision_category: str
    proposed_action_type: SocialActionType
    executed_success: bool | None = None
    latency_ms: float = 0.0
    llm_call_count: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    architecture: str = "pipeline"
    previous_architecture: str | None = None
    architecture_switched: bool = False
    selection_reason: str = "legacy_baseline"
    selection_signals: dict[str, float] = Field(default_factory=dict)
    retrieved_memory_ids: list[str] = Field(default_factory=list)
    selected_memory_ids: list[str] = Field(default_factory=list)
    attention_scores: dict[str, float] = Field(default_factory=dict)
    belief_count: int = 0
    uncertainty: float = 0.0
    goal_id: str | None = None
    goal_kind: str | None = None
    goal_status: str | None = None
    goal_attempts: int = 0
    goal_max_steps: int = 0
    goal_progress: float = 0.0
    goal_advanced: bool = False
    goal_completed: bool = False
    goal_expired: bool = False
    goal_generated: bool = False
    goal_step_action_types: list[str] = Field(default_factory=list)
    selected_option_id: str | None = None
    target_post_id: str | None = None
    stages: list[str] = Field(default_factory=list)
    branch_choices: dict[str, str] = Field(default_factory=dict)
    branch_conflict: bool = False
    feedback_passes: int = 0
    review_issues: list[str] = Field(default_factory=list)
    coordination_issues: list[str] = Field(default_factory=list)
    component_calls: int = 0
    execution_event_ids: list[str] = Field(default_factory=list)
    validation_reason: str | None = None
