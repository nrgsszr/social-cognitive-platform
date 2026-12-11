"""Phase-1 reference ``MemoryEngine`` implementations (Student 1).

Deterministic stand-ins only. Must not import environment or gateway.
Internal stores are typed — no ``dict[str, Any]``.
"""

from __future__ import annotations

import hashlib
import math
from collections import deque
from dataclasses import dataclass

from core.schemas import ExperienceRecord, MemoryContext, Perception


class NullMemoryEngine:
    """No persistence. Retrieve always returns an empty context."""

    def retrieve(
        self,
        agent_id: str,
        perception: Perception,
        tick: int,
    ) -> MemoryContext:
        del perception
        return MemoryContext(
            agent_id=agent_id,
            tick=tick,
            retrieved_records=[],
            summary=None,
        )

    def store(self, record: ExperienceRecord) -> None:
        del record


class FifoMemoryEngine:
    """Bounded per-agent episodic FIFO. Oldest records drop first."""

    def __init__(self, capacity: int = 32) -> None:
        if capacity < 1:
            raise ValueError("fifo capacity must be >= 1")
        self._capacity = capacity
        self._buffers: dict[str, deque[ExperienceRecord]] = {}

    @property
    def capacity(self) -> int:
        return self._capacity

    def retrieve(
        self,
        agent_id: str,
        perception: Perception,
        tick: int,
    ) -> MemoryContext:
        del perception
        buffer = self._buffers.get(agent_id)
        records = list(buffer) if buffer is not None else []
        return MemoryContext(
            agent_id=agent_id,
            tick=tick,
            retrieved_records=records,
            summary=None,
        )

    def store(self, record: ExperienceRecord) -> None:
        buffer = self._buffers.get(record.agent_id)
        if buffer is None:
            buffer = deque(maxlen=self._capacity)
            self._buffers[record.agent_id] = buffer
        buffer.append(record)


@dataclass(frozen=True)
class _VectorEntry:
    """One stored experience plus its deterministic mock embedding."""

    record: ExperienceRecord
    embedding: tuple[float, ...]


class MockVectorMemoryEngine:
    """Complete deterministic vector-memory stand-in (not a stub).

    Embeddings are hash-derived floats of fixed ``embedding_dimensions``.
    Retrieve returns the top-``top_k`` stored records for the agent by cosine
    similarity to a perception embedding. No gateway / environment access.
    """

    def __init__(
        self,
        *,
        embedding_dimensions: int = 8,
        top_k: int = 5,
        capacity: int | None = None,
        embedding_model_id: str = "mock-emb-v1",
    ) -> None:
        if embedding_dimensions < 1:
            raise ValueError("embedding_dimensions must be >= 1")
        if top_k < 1:
            raise ValueError("top_k must be >= 1")
        if capacity is not None and capacity < 1:
            raise ValueError("capacity must be >= 1 when set")
        self._dims = embedding_dimensions
        self._top_k = top_k
        self._capacity = capacity
        self._embedding_model_id = embedding_model_id
        self._entries: dict[str, list[_VectorEntry]] = {}

    @property
    def embedding_dimensions(self) -> int:
        return self._dims

    @property
    def embedding_model_id(self) -> str:
        return self._embedding_model_id

    def retrieve(
        self,
        agent_id: str,
        perception: Perception,
        tick: int,
    ) -> MemoryContext:
        entries = self._entries.get(agent_id, [])
        if not entries:
            return MemoryContext(
                agent_id=agent_id,
                tick=tick,
                retrieved_records=[],
                summary=None,
            )
        query = self._embed_text(self._perception_fingerprint(perception))
        ranked = sorted(
            entries,
            key=lambda entry: self._cosine(query, entry.embedding),
            reverse=True,
        )
        selected = ranked[: self._top_k]
        records = [entry.record for entry in selected]
        summary = (
            f"mock-vector top_k={len(records)} "
            f"model={self._embedding_model_id} dims={self._dims}"
        )
        return MemoryContext(
            agent_id=agent_id,
            tick=tick,
            retrieved_records=records,
            summary=summary,
        )

    def store(self, record: ExperienceRecord) -> None:
        embedding = self._embed_text(self._record_fingerprint(record))
        entry = _VectorEntry(record=record, embedding=embedding)
        bucket = self._entries.setdefault(record.agent_id, [])
        bucket.append(entry)
        if self._capacity is not None and len(bucket) > self._capacity:
            del bucket[0 : len(bucket) - self._capacity]

    def _perception_fingerprint(self, perception: Perception) -> str:
        visible = ",".join(perception.visible_agent_ids)
        return (
            f"p|{perception.agent_id}|{perception.tick}|"
            f"{perception.position[0]},{perception.position[1]}|{visible}"
        )

    def _record_fingerprint(self, record: ExperienceRecord) -> str:
        action = record.proposed_action
        return (
            f"r|{record.agent_id}|{record.tick}|"
            f"{action.action_type}|{record.action_result.success}|"
            f"{record.action_result.action_origin}"
        )

    def _embed_text(self, text: str) -> tuple[float, ...]:
        digest = hashlib.sha256(
            f"{self._embedding_model_id}\0{text}".encode("utf-8")
        ).digest()
        values: list[float] = []
        # Stretch digest across requested dimensions deterministically.
        while len(values) < self._dims:
            for index in range(0, len(digest) - 1, 2):
                raw = int.from_bytes(digest[index : index + 2], "big")
                values.append((raw / 65535.0) * 2.0 - 1.0)
                if len(values) >= self._dims:
                    break
            digest = hashlib.sha256(digest).digest()
        # L2-normalize for stable cosine ranking.
        norm = math.sqrt(sum(v * v for v in values)) or 1.0
        return tuple(v / norm for v in values)

    @staticmethod
    def _cosine(a: tuple[float, ...], b: tuple[float, ...]) -> float:
        return sum(x * y for x, y in zip(a, b, strict=True))
