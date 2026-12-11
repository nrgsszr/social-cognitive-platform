"""Temporary, per-decision data. Persistent cognition lives in state.py."""

from __future__ import annotations

from core.cognitive_config import ActionName
from core.cognitive_schemas import CognitiveModel, CognitiveState, MemoryItem
from core.social_schemas import FeedItem, SocialPerception


class DecisionContext(CognitiveModel):
    agent_id: str
    tick: int
    topic: str
    perception: SocialPerception
    attended: tuple[FeedItem, ...]
    memories: tuple[MemoryItem, ...]
    state: CognitiveState
    allowed_actions: tuple[ActionName, ...]

    @property
    def required_actions(self) -> tuple[ActionName, ...]:
        goal = self.state.current_goal
        step = goal.current_step if goal else None
        return step.action_types if step else ()

    def was_executed(self, action_type: str, target_post_id: str) -> bool:
        return any(
            h.success and h.action_type == action_type and h.target_post_id == target_post_id
            for h in self.state.action_history
        )
