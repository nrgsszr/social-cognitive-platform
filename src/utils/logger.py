"""Structured JSONL logging with per-key causal sequence numbers.

Causal Trace ID format (CONTRACTS.md §22.1)::

    {run_id}:{tick}:{phase}:{agent_id}:{sequence_no}

World-level records use the literal agent token ``-``.
``sequence_no`` is per ``(run_id, tick, phase, agent_id)``, starts at 0,
strictly increases without gaps, and is independent of the global event count.

The persistence contract applies to **written** ``events.jsonl`` lines:
``sequence_no`` and ``causal_trace_id`` are assigned atomically with the
append under one lock. Caller-supplied values are ignored and overwritten.
"""

from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any

try:
    import structlog
    from structlog.typing import EventDict, WrappedLogger
except ModuleNotFoundError:  # minimal runtime fallback; JSONL persistence is stdlib-only
    structlog = None  # type: ignore[assignment]
    EventDict = dict[str, object]  # type: ignore[misc,assignment]
    WrappedLogger = object  # type: ignore[misc,assignment]

from core.config import LoggingConfig
from core.schemas import BehavioralSnapshot, EngineLogRecord, PhaseName

WORLD_AGENT_TOKEN = "-"

_SequenceKey = tuple[str, int, str, str]


def format_causal_trace_id(
    run_id: str,
    tick: int,
    phase: PhaseName | str,
    agent_id: str | None,
    sequence_no: int,
) -> str:
    """Build the frozen Causal Trace ID string."""
    agent_token = WORLD_AGENT_TOKEN if agent_id is None else agent_id
    return f"{run_id}:{tick}:{phase}:{agent_token}:{sequence_no}"


def _agent_key_token(agent_id: str | None) -> str:
    return WORLD_AGENT_TOKEN if agent_id is None else agent_id


class SequenceNumberAllocator:
    """Thread-safe, per-key gap-free ``sequence_no`` allocator (in-memory only).

    Prefer ``SimulationLogger.log_engine_record``, which assigns sequence
    numbers atomically with persistence. This helper remains for isolated
    counter tests.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._counters: dict[_SequenceKey, int] = {}

    def next(
        self,
        run_id: str,
        tick: int,
        phase: PhaseName | str,
        agent_id: str | None,
    ) -> int:
        key: _SequenceKey = (run_id, tick, str(phase), _agent_key_token(agent_id))
        with self._lock:
            value = self._counters.get(key, 0)
            self._counters[key] = value + 1
            return value


def _json_serializer(obj: Any) -> Any:
    if hasattr(obj, "model_dump"):
        return obj.model_dump(mode="json")
    raise TypeError(f"Object of type {type(obj)!r} is not JSON serializable")


def _add_causal_fields(
    _logger: WrappedLogger,
    _method_name: str,
    event_dict: EventDict,
) -> EventDict:
    """Ensure causal fields required by every structured event are present."""
    required = ("run_id", "tick", "phase", "agent_id", "sequence_no")
    missing = [name for name in required if name not in event_dict]
    if missing:
        raise ValueError(f"structured log event missing required fields: {missing}")
    if "causal_trace_id" not in event_dict:
        event_dict["causal_trace_id"] = format_causal_trace_id(
            str(event_dict["run_id"]),
            int(event_dict["tick"]),
            str(event_dict["phase"]),
            event_dict["agent_id"] if event_dict["agent_id"] is not None else None,
            int(event_dict["sequence_no"]),
        )
    return event_dict


class SimulationLogger:
    """Engine-facing logger: assigns sequence numbers atomically with JSONL writes."""

    def __init__(
        self,
        run_dir: str | Path,
        logging_config: LoggingConfig | None = None,
        *,
        is_replay: bool = False,
    ) -> None:
        self._run_dir = Path(run_dir)
        self._config = logging_config or LoggingConfig()
        self._is_replay = is_replay
        self._persist_lock = threading.Lock()
        self._counters: dict[_SequenceKey, int] = {}
        self._run_dir.mkdir(parents=True, exist_ok=True)
        self._events_path = self._run_dir / self._config.events_filename
        self._behavior_path = self._run_dir / self._config.behavior_filename
        self._structlog = structlog.get_logger("simulation") if structlog is not None else None

    @property
    def events_path(self) -> Path:
        return self._events_path

    @property
    def behavior_path(self) -> Path:
        return self._behavior_path

    def event_context_template(
        self,
        run_id: str,
        tick: int,
        phase: PhaseName | str,
        agent_id: str | None,
    ) -> dict[str, object]:
        """Return identity fields known before persist (no sequence allocation)."""
        return {
            "run_id": run_id,
            "tick": tick,
            "phase": phase,
            "agent_id": agent_id,
            "is_replay": self._is_replay,
        }

    def log_engine_record(
        self,
        record: EngineLogRecord,
        *,
        preserve_causal_identity: bool = False,
    ) -> EngineLogRecord:
        """Append one ``EngineLogRecord``, assigning ``sequence_no`` at persist time.

        Caller-supplied ``sequence_no`` and ``causal_trace_id`` are ignored and
        overwritten so clients cannot bypass or corrupt the per-key contract,
        unless ``preserve_causal_identity=True`` (replay copying an original
        causal ID). Allocation and append share one lock so concurrent writers
        cannot persist out-of-order sequence numbers for the same key, and an
        allocated number is always written (no silent gaps).
        """
        if not self._config.jsonl_enabled:
            return record

        with self._persist_lock:
            key: _SequenceKey = (
                record.run_id,
                record.tick,
                str(record.phase),
                _agent_key_token(record.agent_id),
            )
            if preserve_causal_identity:
                sequence_no = record.sequence_no
                causal_trace_id = record.causal_trace_id
                # Keep allocator monotonic for any later non-preserved writes.
                self._counters[key] = max(self._counters.get(key, 0), sequence_no + 1)
            else:
                sequence_no = self._counters.get(key, 0)
                self._counters[key] = sequence_no + 1
                causal_trace_id = format_causal_trace_id(
                    record.run_id,
                    record.tick,
                    record.phase,
                    record.agent_id,
                    sequence_no,
                )
            fixed = record.model_copy(
                update={
                    "sequence_no": sequence_no,
                    "causal_trace_id": causal_trace_id,
                    "is_replay": self._is_replay,
                }
            )
            payload = fixed.model_dump(mode="json")
            line = json.dumps(payload, ensure_ascii=False, default=_json_serializer)
            with self._events_path.open("a", encoding="utf-8") as handle:
                handle.write(line)
                handle.write("\n")

        if self._structlog is not None:
            self._structlog.info(
                "engine_record",
                record_type=payload.get("record_type"),
                run_id=payload["run_id"],
                tick=payload["tick"],
                phase=payload["phase"],
                agent_id=payload.get("agent_id"),
                sequence_no=payload["sequence_no"],
                causal_trace_id=payload["causal_trace_id"],
            )
        return fixed

    def write_behavior_snapshot(self, snapshot: BehavioralSnapshot) -> None:
        """Append one ``BehavioralSnapshot`` line (engine-owned write path)."""
        if not self._config.jsonl_enabled:
            return
        line = json.dumps(
            snapshot.model_dump(mode="json"),
            ensure_ascii=False,
            default=_json_serializer,
        )
        with self._persist_lock:
            with self._behavior_path.open("a", encoding="utf-8") as handle:
                handle.write(line)
                handle.write("\n")


def configure_structlog() -> None:
    """Configure process-wide structlog for JSON-shaped event dicts."""
    if structlog is None:
        return
    structlog.configure(
        processors=[
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            _add_causal_fields,
            structlog.processors.JSONRenderer(),
        ],
        wrapper_class=structlog.BoundLogger,
        context_class=dict,
        logger_factory=structlog.PrintLoggerFactory(),
        cache_logger_on_first_use=True,
    )


__all__ = [
    "WORLD_AGENT_TOKEN",
    "SequenceNumberAllocator",
    "SimulationLogger",
    "configure_structlog",
    "format_causal_trace_id",
]
