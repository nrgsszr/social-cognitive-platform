"""Social environment adapter. OASIS imports are isolated here.

The deterministic reference backend is authoritative in this delivered build. OASIS-specific
imports and future backend wiring are intentionally confined to this adapter boundary. The
runtime used for this migration could not install camel-oasis, so strict OASIS execution is
rejected rather than silently faked. OASIS never chooses actions.
"""

from __future__ import annotations

from dataclasses import dataclass
from importlib.util import find_spec
from typing import Any

from core.social_config import SocialActionsConfig
from core.social_schemas import *
from environments.social_topology import DirectedFollowerGraph


@dataclass
class _Post:
    post_id: str
    author_id: str
    content: str
    created_tick: int
    reply_to: str | None = None
    quote_of: str | None = None
    repost_of: str | None = None


class OasisSocialEnvironmentAdapter:
    def __init__(
        self,
        agent_ids: list[str],
        topology: DirectedFollowerGraph,
        actions: SocialActionsConfig,
        *,
        topic: str | None = None,
        max_feed_items: int = 50,
        backend: str = "auto",
        profiles: dict[str, dict[str, str]] | None = None,
    ):
        self._agent_ids = tuple(agent_ids)
        self._topology = topology
        self._actions = actions
        self._topic = topic
        self._max_feed_items = max_feed_items
        self._states = {
            a: SocialAgentState(agent_id=a, profile_metadata=(profiles or {}).get(a, {}))
            for a in agent_ids
        }
        self._posts: dict[str, _Post] = {}
        self._likes: set[tuple[str, str]] = set()
        self._events: list[SocialEvent] = []
        self._exposures: list[dict[str, Any]] = []
        self._counter = 0
        self._autonomous_calls = 0
        installed = find_spec("oasis") is not None
        if backend == "oasis":
            if not installed:
                raise RuntimeError("camel-oasis==0.2.5 is required for backend='oasis'")
            raise RuntimeError(
                "strict OASIS backend was not acceptance-tested in the migration sandbox; use backend='auto' or 'in_memory' until OASIS acceptance testing is completed"
            )
        self.backend_name = "deterministic-reference"

    @property
    def agent_ids(self) -> tuple[str, ...]:
        return self._agent_ids

    @property
    def autonomous_decision_calls(self) -> int:
        return self._autonomous_calls

    @property
    def topology(self) -> DirectedFollowerGraph:
        return self._topology

    @property
    def events(self) -> list[SocialEvent]:
        return list(self._events)

    @property
    def exposures(self) -> list[dict[str, Any]]:
        return list(self._exposures)

    def collect_perception(self, agent_id: str, tick: int) -> SocialPerception:
        visible = []
        following = self._topology.following(agent_id)
        for p in self._posts.values():
            if p.author_id in following:
                visible.append(p)
        visible.sort(key=lambda p: (p.created_tick, p.post_id), reverse=True)
        visible = visible[: self._max_feed_items]
        items = []
        for p in visible:
            likes = sum(1 for _, pid in self._likes if pid == p.post_id)
            reps = sum(1 for q in self._posts.values() if q.repost_of == p.post_id)
            replies = sum(1 for q in self._posts.values() if q.reply_to == p.post_id)
            items.append(
                FeedItem(
                    post_id=p.post_id,
                    author_id=p.author_id,
                    content=p.content,
                    created_tick=p.created_tick,
                    reply_to=p.reply_to,
                    quote_of=p.quote_of,
                    repost_of=p.repost_of,
                    like_count=likes,
                    repost_count=reps,
                    reply_count=replies,
                )
            )
            self._exposures.append(
                {
                    "tick": tick,
                    "viewer_id": agent_id,
                    "post_id": p.post_id,
                    "author_id": p.author_id,
                }
            )
        visible_ids = {p.post_id for p in items}
        return SocialPerception(
            agent_id=agent_id,
            tick=tick,
            topic_context=self._topic,
            feed_items=items,
            relevant_event_ids=[
                e.event_id
                for e in self._events
                if e.tick == tick - 1
                and (
                    e.agent_id == agent_id
                    or getattr(e, "post_id", None) in visible_ids
                    or getattr(e, "target_post_id", None) in visible_ids
                )
            ],
        )

    def validate_action(self, action: SocialAction) -> ActionValidation:
        if action.agent_id not in self._states:
            return ActionValidation(accepted=False, reason="unknown_agent")
        if not self._actions.enabled(action.action_type):
            return ActionValidation(accepted=False, reason="action_disabled")
        target = getattr(action, "target_post_id", None)
        if target is not None and target not in self._posts:
            return ActionValidation(accepted=False, reason="unknown_post")
        if isinstance(action, FollowAction):
            if action.target_agent_id not in self._states:
                return ActionValidation(accepted=False, reason="unknown_target_agent")
            if action.agent_id == action.target_agent_id:
                return ActionValidation(accepted=False, reason="self_follow")
            if self._topology.follows(action.agent_id, action.target_agent_id):
                return ActionValidation(accepted=False, reason="already_following")
        if isinstance(action, UnfollowAction):
            if action.target_agent_id not in self._states:
                return ActionValidation(accepted=False, reason="unknown_target_agent")
            if not self._topology.follows(action.agent_id, action.target_agent_id):
                return ActionValidation(accepted=False, reason="not_following")
        return ActionValidation(accepted=True)

    def _id(self, prefix: str) -> str:
        self._counter += 1
        return f"{prefix}_{self._counter:06d}"

    def execute_action(self, action: SocialAction, tick: int) -> SocialActionResult:
        val = self.validate_action(action)
        if not val.accepted:
            return SocialActionResult(tick=tick, action=action, success=False, validation=val)
        evs: list[SocialEvent] = []
        if isinstance(action, NoOpAction):
            pass
        elif isinstance(action, CreatePostAction):
            pid = self._id("post")
            self._posts[pid] = _Post(pid, action.agent_id, action.content, tick)
            evs = [
                PostCreatedEvent(
                    event_id=self._id("event"),
                    tick=tick,
                    agent_id=action.agent_id,
                    post_id=pid,
                    content=action.content,
                )
            ]
        elif isinstance(action, ReplyAction):
            pid = self._id("post")
            self._posts[pid] = _Post(
                pid, action.agent_id, action.content, tick, reply_to=action.target_post_id
            )
            evs = [
                ReplyCreatedEvent(
                    event_id=self._id("event"),
                    tick=tick,
                    agent_id=action.agent_id,
                    post_id=pid,
                    target_post_id=action.target_post_id,
                    content=action.content,
                )
            ]
        elif isinstance(action, LikePostAction):
            self._likes.add((action.agent_id, action.target_post_id))
            evs = [
                PostLikedEvent(
                    event_id=self._id("event"),
                    tick=tick,
                    agent_id=action.agent_id,
                    target_post_id=action.target_post_id,
                )
            ]
        elif isinstance(action, RepostAction):
            src = self._posts[action.target_post_id]
            pid = self._id("post")
            self._posts[pid] = _Post(pid, action.agent_id, src.content, tick, repost_of=src.post_id)
            evs = [
                PostRepostedEvent(
                    event_id=self._id("event"),
                    tick=tick,
                    agent_id=action.agent_id,
                    post_id=pid,
                    target_post_id=src.post_id,
                )
            ]
        elif isinstance(action, QuotePostAction):
            pid = self._id("post")
            self._posts[pid] = _Post(
                pid, action.agent_id, action.content, tick, quote_of=action.target_post_id
            )
            evs = [
                QuotePostCreatedEvent(
                    event_id=self._id("event"),
                    tick=tick,
                    agent_id=action.agent_id,
                    post_id=pid,
                    target_post_id=action.target_post_id,
                    content=action.content,
                )
            ]
        elif isinstance(action, FollowAction):
            self._topology.add_follow(action.agent_id, action.target_agent_id)
            evs = [
                FollowCreatedEvent(
                    event_id=self._id("event"),
                    tick=tick,
                    agent_id=action.agent_id,
                    target_agent_id=action.target_agent_id,
                )
            ]
        elif isinstance(action, UnfollowAction):
            self._topology.remove_follow(action.agent_id, action.target_agent_id)
            evs = [
                FollowRemovedEvent(
                    event_id=self._id("event"),
                    tick=tick,
                    agent_id=action.agent_id,
                    target_agent_id=action.target_agent_id,
                )
            ]
        self._events.extend(evs)
        return SocialActionResult(
            tick=tick, action=action, success=True, validation=val, events=evs
        )

    def snapshot(self) -> dict[str, Any]:
        return {
            "agent_ids": list(self._agent_ids),
            "topology": self._topology.snapshot(),
            "posts": [p.__dict__ for p in self._posts.values()],
            "likes": sorted([list(x) for x in self._likes]),
            "events": [e.model_dump(mode="json") for e in self._events],
            "exposures": list(self._exposures),
            "backend": self.backend_name,
        }
