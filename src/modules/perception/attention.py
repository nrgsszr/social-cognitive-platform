"""Transparent lexical attention baseline supporting Unicode, including Persian."""

from __future__ import annotations

import re

from core.cognitive_schemas import CognitiveState
from core.social_schemas import FeedItem, SocialPerception


def words(text: str) -> set[str]:
    text = text.casefold().replace("ي", "ی").replace("ك", "ک").replace("\u200c", " ")
    return set(re.findall(r"[^\W_]+", text, flags=re.UNICODE))


def relevance(text: str, topic: str, interests: tuple[str, ...] = ()) -> float:
    target = words(topic) | words(" ".join(interests))
    return len(words(text) & target) / max(1, len(target))


class ObservationAttention:
    def __init__(self, limit: int = 5):
        self.limit = limit

    def select(
        self, perception: SocialPerception, state: CognitiveState
    ) -> tuple[tuple[FeedItem, ...], dict[str, float]]:
        known = {b.source_id for b in state.beliefs if b.source == "observation"}
        scores = {
            p.post_id: relevance(p.content, state.topic, state.interests)
            + 0.15 / (1 + max(0, perception.tick - p.created_tick))
            + (0.1 if p.post_id not in known else 0.0)
            for p in perception.feed_items
        }
        ranked = sorted(
            perception.feed_items,
            key=lambda p: (-scores[p.post_id], -p.created_tick, p.post_id),
        )
        return tuple(ranked[: self.limit]), scores
