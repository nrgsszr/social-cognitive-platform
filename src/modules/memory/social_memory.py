"""Small domain-independent FIFO textual memory for Social V2 baseline."""

from __future__ import annotations

from collections import defaultdict, deque

from core.cognitive_schemas import MemoryItem
from core.social_schemas import SocialAction, SocialActionResult, SocialPerception


class SocialFifoMemory:
    def __init__(self, capacity: int = 32):
        if capacity < 1:
            raise ValueError("memory capacity must be positive")
        self._capacity = capacity
        self._data: dict[str, deque[MemoryItem]] = defaultdict(lambda: deque(maxlen=capacity))

    def retrieve(self, agent_id: str, perception: SocialPerception, tick: int) -> list[str]:
        return [item.text for item in self.retrieve_records(agent_id, perception, tick)]

    def retrieve_records(
        self, agent_id: str, perception: SocialPerception, tick: int
    ) -> list[MemoryItem]:
        if perception.agent_id != agent_id:
            raise ValueError("memory owner mismatch")
        return list(self._data[agent_id])

    def store(
        self,
        agent_id: str,
        perception: SocialPerception,
        action: SocialAction,
        result: SocialActionResult,
        tick: int,
    ) -> None:
        if perception.agent_id != agent_id or action.agent_id != agent_id:
            raise ValueError("memory owner mismatch")
        existing = {m.post_id for m in self._data[agent_id] if m.kind == "observation"}
        for item in perception.feed_items:
            if item.post_id not in existing:
                self._data[agent_id].append(
                    MemoryItem(
                        memory_id=f"{agent_id}:post:{item.post_id}",
                        agent_id=agent_id,
                        tick=tick,
                        text=item.content,
                        post_id=item.post_id,
                        author_id=item.author_id,
                    )
                )
        seen = ",".join(x.post_id for x in perception.feed_items) or "none"
        self._data[agent_id].append(
            MemoryItem(
                memory_id=f"{agent_id}:outcome:{tick}",
                agent_id=agent_id,
                tick=tick,
                kind="outcome",
                text=f"tick={tick}; seen={seen}; action={action.action_type}; success={result.success}",
                evidence_ids=tuple(e.event_id for e in result.events),
            )
        )
