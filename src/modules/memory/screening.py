"""Decision-time screening AFTER retrieval; does not alter stored memories."""

from __future__ import annotations

from core.cognitive_schemas import CognitiveState, MemoryItem
from core.social_schemas import FeedItem
from modules.perception.attention import relevance


class MemoryScreener:
    def __init__(self, limit: int = 8):
        self.limit = limit

    def select(
        self,
        agent_id: str,
        memories: list[MemoryItem],
        state: CognitiveState,
        attended: tuple[FeedItem, ...],
        tick: int,
    ) -> tuple[MemoryItem, ...]:
        visible = {p.post_id for p in attended}
        unique: dict[str, MemoryItem] = {}
        for m in memories:
            if m.agent_id != agent_id:
                raise ValueError("cross-agent memory access is forbidden")
            if m.tick > tick:
                raise ValueError("future memory cannot enter a decision")
            unique[m.memory_id] = m

        def score(m: MemoryItem) -> float:
            return (
                relevance(m.text, state.topic, state.interests)
                + (0.5 if m.post_id in visible else 0)
                + (0.3 if m.kind == "outcome" else 0)
                + 0.2 / (1 + max(0, tick - m.tick))
            )

        ranked = sorted(unique.values(), key=lambda m: (-score(m), -m.tick, m.memory_id))
        return tuple(ranked[: self.limit])
