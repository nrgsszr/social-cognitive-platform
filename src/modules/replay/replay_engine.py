"""Platform replay engine (Phase 7) — reconstruction + deterministic execution.

Replay is an analysis/reproduction operation, **not** a new simulation run.
It never calls the LLM Gateway or ``PolicyEngine``, never re-plans, never
overwrites original artifacts, and writes only under
``runs/<original_run_dir>/replay/`` with ``is_replay=True``.
"""

from __future__ import annotations

import json
import random
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pydantic import TypeAdapter

from core.config import LoggingConfig, RunManifest, SimulationConfig
from core.engine import ExecutionReplayTick, JsonlMetricsEmitter, SimulationEngine
from core.protocols import BehaviorObserver, MemoryEngine
from core.schemas import (
    ActionOrigin,
    ActionProposal,
    ActionProposedLog,
    ActionResult,
    ActionExecutedLog,
    AgentState,
    BehavioralSnapshot,
    EngineLogRecord,
    ExecutionOrderLog,
    FailureReason,
    FallbackTriggeredLog,
    Perception,
    PerceptionCollectedLog,
    StateSnapshotLog,
)
from environments.base import EnvironmentAdapter
from modules.behavior.observer import DefaultBehaviorObserver
from modules.evaluation.macro_eval import write_evaluation
from modules.memory.mock_memory import NullMemoryEngine
from utils.logger import SimulationLogger

_ENGINE_LOG_ADAPTER: TypeAdapter[EngineLogRecord] = TypeAdapter(EngineLogRecord)
_BEHAVIOR_ADAPTER: TypeAdapter[BehavioralSnapshot] = TypeAdapter(BehavioralSnapshot)


class ReplayMustNotPlanError(RuntimeError):
    """Raised if anything attempts planning during replay."""


class _ForbiddenPolicy:
    """Policy stub that fails loudly if ``propose`` is ever reached."""

    def propose(
        self,
        agent_id: str,
        perception: Perception,
        memory: object,
        tick: int,
    ) -> ActionProposal:
        del agent_id, perception, memory, tick
        raise ReplayMustNotPlanError(
            "ReplayEngine must not call PolicyEngine / LLM Gateway"
        )


@dataclass
class ReconstructedTimeline:
    """In-memory reconstruction of a recorded run (no world mutation)."""

    run_id: str
    events: list[EngineLogRecord]
    snapshots: list[BehavioralSnapshot]
    perceptions_by_tick: dict[int, dict[str, Perception]] = field(default_factory=dict)
    proposals_by_tick: dict[int, dict[str, ActionProposal]] = field(
        default_factory=dict
    )
    results_by_tick: dict[int, dict[str, ActionResult]] = field(default_factory=dict)
    execution_order_by_tick: dict[int, list[str]] = field(default_factory=dict)
    state_snapshots_by_tick: dict[int, dict[str, AgentState]] = field(
        default_factory=dict
    )


class ReplayEngine:
    """Load recorded artifacts; reconstruct and/or re-execute without planning."""

    def __init__(self, run_dir: str | Path) -> None:
        self._run_dir = Path(run_dir)
        if not self._run_dir.is_dir():
            raise FileNotFoundError(f"run directory not found: {self._run_dir}")

    @property
    def run_dir(self) -> Path:
        return self._run_dir

    @property
    def replay_dir(self) -> Path:
        return self._run_dir / "replay"

    def reconstruct(self) -> ReconstructedTimeline:
        """Event/state reconstruction from original JSONL (no side effects)."""
        events = _load_engine_events(self._run_dir / "events.jsonl")
        snapshots = _load_behavior(self._run_dir / "behavior.jsonl")
        run_id = _infer_run_id(events, snapshots, self._run_dir)

        perceptions_by_tick: dict[int, dict[str, Perception]] = {}
        proposals_by_tick: dict[int, dict[str, ActionProposal]] = {}
        results_by_tick: dict[int, dict[str, ActionResult]] = {}
        execution_order_by_tick: dict[int, list[str]] = {}
        state_snapshots_by_tick: dict[int, dict[str, AgentState]] = {}

        for record in events:
            if isinstance(record, PerceptionCollectedLog):
                perceptions_by_tick.setdefault(record.tick, {})[
                    record.perception.agent_id
                ] = record.perception
            elif isinstance(record, ActionProposedLog):
                proposals_by_tick.setdefault(record.tick, {})[
                    record.proposed_action.agent_id
                ] = record.proposed_action
            elif isinstance(record, ActionExecutedLog):
                results_by_tick.setdefault(record.tick, {})[
                    record.action_result.agent_id
                ] = record.action_result
            elif isinstance(record, ExecutionOrderLog):
                execution_order_by_tick[record.tick] = list(record.agent_ids)
            elif isinstance(record, StateSnapshotLog):
                state_snapshots_by_tick[record.tick] = dict(record.states)

        return ReconstructedTimeline(
            run_id=run_id,
            events=events,
            snapshots=snapshots,
            perceptions_by_tick=perceptions_by_tick,
            proposals_by_tick=proposals_by_tick,
            results_by_tick=results_by_tick,
            execution_order_by_tick=execution_order_by_tick,
            state_snapshots_by_tick=state_snapshots_by_tick,
        )

    def write_reconstruction_artifacts(self) -> Path:
        """Write annotated reconstruction copies under ``replay/`` only.

        ``replay/events.jsonl`` is owned by the replay engine **via**
        ``SimulationLogger`` (ARTIFACT_OWNERSHIP.md §3).
        """
        timeline = self.reconstruct()
        out = self.replay_dir
        if out.exists():
            for child in out.iterdir():
                if child.is_file():
                    child.unlink()
        out.mkdir(parents=True, exist_ok=True)

        logger = SimulationLogger(out, LoggingConfig(), is_replay=True)
        for record in timeline.events:
            logger.log_engine_record(record, preserve_causal_identity=True)
        for snap in timeline.snapshots:
            logger.write_behavior_snapshot(snap)
        self._write_replay_manifest(timeline.run_id)
        return out

    def run_execution_replay(
        self,
        *,
        environment: EnvironmentAdapter,
        config: SimulationConfig,
        memory: MemoryEngine | None = None,
        observer: BehaviorObserver | None = None,
        agent_ids: Sequence[str] | None = None,
        write_evaluation_artifact: bool = False,
    ) -> Path:
        """Deterministic execution replay into ``runs/<run>/replay/``.

        Allowed to differ from the original: ``duration_ms``, UTC stamps, and
        new-file ``sequence_no`` except where original causal IDs are copied.
        Does not claim live-LLM reproducibility.
        """
        timeline = self.reconstruct()
        original_bytes = _fingerprint_original_artifacts(self._run_dir)

        replay_dir = self.replay_dir
        if replay_dir.exists():
            # Fresh replay tree; never touch original files.
            for child in replay_dir.iterdir():
                if child.is_file():
                    child.unlink()
        replay_dir.mkdir(parents=True, exist_ok=True)

        ids = list(agent_ids) if agent_ids is not None else _agent_ids_from_timeline(
            timeline
        )
        if not ids:
            raise ValueError("execution replay requires at least one agent id")

        # Isolated memory; original disk store is never opened.
        mem = memory if memory is not None else NullMemoryEngine()
        obs = observer if observer is not None else DefaultBehaviorObserver()
        policy = _ForbiddenPolicy()

        # Initialize adapter then restore per-tick; RNG is unused for shuffle.
        environment.initialize(ids, random.Random(0))

        logger = SimulationLogger(
            replay_dir,
            config.logging if config.logging is not None else LoggingConfig(),
            is_replay=True,
        )
        metrics = JsonlMetricsEmitter(logger)
        engine = SimulationEngine(
            run_id=timeline.run_id,
            run_dir=replay_dir,
            config=config,
            environment=environment,
            memory=mem,
            policy=policy,
            observer=obs,
            metrics=metrics,
            environment_rng=random.Random(0),
            logger=logger,
        )

        tick_inputs = _build_execution_ticks(timeline)
        engine.run_execution_replay(tick_inputs)

        self._write_replay_manifest(timeline.run_id)
        if write_evaluation_artifact:
            write_evaluation(replay_dir, run_id=timeline.run_id)

        _assert_originals_unchanged(self._run_dir, original_bytes)
        return replay_dir

    def _write_replay_manifest(self, run_id: str) -> Path:
        original = _try_load_run_manifest(self._run_dir)
        now = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        if original is not None:
            data = original.model_dump(mode="json")
            data["is_replay"] = True
            data["run_id"] = run_id
            data["ended_at_utc"] = now
            manifest = RunManifest.model_validate(data)
        else:
            manifest = RunManifest(
                taxonomy_version="phase1-closed-v1",
                run_id=run_id,
                experiment_id="replay",
                run_seed=0,
                stream_seeds={
                    "environment_rng": 0,
                    "conflict_resolution_rng": 0,
                    "agent_initialization_rng": 0,
                    "mock_llm_rng": 0,
                },
                git_sha="UNKNOWN",
                lockfile_sha256="UNKNOWN",
                started_at_utc=now,
                ended_at_utc=now,
                model_id="mock-llm-v1",
                prompt_version="v1",
                prompt_template_sha256="UNKNOWN",
                embedding_model_id="mock-emb-v1",
                embedding_dimensions=8,
                max_concurrency=1,
                timeout_seconds=1.0,
                execution_mode="measurement",
                population_size=0,
                memory_type="null",
                policy_type="replay_forbidden",
                topology="unknown",
                is_replay=True,
            )
        path = self.replay_dir / "replay_manifest.json"
        self.replay_dir.mkdir(parents=True, exist_ok=True)
        path.write_text(manifest.model_dump_json(indent=2) + "\n", encoding="utf-8")
        return path


def _build_execution_ticks(
    timeline: ReconstructedTimeline,
) -> list[ExecutionReplayTick]:
    ticks = sorted(
        set(timeline.execution_order_by_tick)
        | set(timeline.state_snapshots_by_tick)
        | set(timeline.proposals_by_tick)
    )
    # Origins / planning failures from action_executed + fallback_triggered.
    origins_by_tick: dict[int, dict[str, ActionOrigin]] = {}
    failures_by_tick: dict[int, dict[str, FailureReason | None]] = {}
    causal_by_tick: dict[int, dict[tuple[str, str | None], str]] = {}

    for record in timeline.events:
        key_agent = record.agent_id
        causal_by_tick.setdefault(record.tick, {})[
            (record.record_type, key_agent)
        ] = record.causal_trace_id
        if isinstance(record, FallbackTriggeredLog):
            failures_by_tick.setdefault(record.tick, {})[record.agent_id or ""] = (
                record.failure_reason
            )
            origins_by_tick.setdefault(record.tick, {})[
                record.agent_id or ""
            ] = "fallback"
        if isinstance(record, ActionExecutedLog):
            result = record.action_result
            origins_by_tick.setdefault(record.tick, {})[result.agent_id] = (
                result.action_origin
            )
            failures_by_tick.setdefault(record.tick, {}).setdefault(
                result.agent_id,
                result.failure_reason if result.action_origin == "fallback" else None,
            )

    built: list[ExecutionReplayTick] = []
    for tick in ticks:
        proposals = timeline.proposals_by_tick.get(tick, {})
        perceptions = timeline.perceptions_by_tick.get(tick, {})
        order = timeline.execution_order_by_tick.get(tick)
        states = timeline.state_snapshots_by_tick.get(tick)
        if order is None or states is None or not proposals:
            continue
        origins = origins_by_tick.get(tick, {})
        failures = failures_by_tick.get(tick, {})
        # Default missing origins to policy for non-fallback agents.
        resolved_origins: dict[str, ActionOrigin] = {}
        resolved_failures: dict[str, FailureReason | None] = {}
        for agent_id in proposals:
            resolved_origins[agent_id] = origins.get(agent_id, "policy")
            resolved_failures[agent_id] = failures.get(agent_id)
            if agent_id not in perceptions:
                # Perceptions should exist; synthesize minimal from state.
                state = states[agent_id]
                perceptions[agent_id] = Perception(
                    agent_id=agent_id,
                    tick=tick,
                    position=state.position,
                )
        built.append(
            ExecutionReplayTick(
                tick=tick,
                perceptions=perceptions,
                proposals=proposals,
                origins=resolved_origins,
                planning_failures=resolved_failures,
                execution_order=list(order),
                pre_states=dict(states),
                original_causal_ids=dict(causal_by_tick.get(tick, {})),
            )
        )
    return built


def _load_engine_events(path: Path) -> list[EngineLogRecord]:
    if not path.is_file():
        return []
    records: list[EngineLogRecord] = []
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            text = line.strip()
            if not text:
                continue
            records.append(_ENGINE_LOG_ADAPTER.validate_json(text))
    return records


def _load_behavior(path: Path) -> list[BehavioralSnapshot]:
    if not path.is_file():
        return []
    snapshots: list[BehavioralSnapshot] = []
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            text = line.strip()
            if not text:
                continue
            snapshots.append(_BEHAVIOR_ADAPTER.validate_json(text))
    return snapshots


def _infer_run_id(
    events: Sequence[EngineLogRecord],
    snapshots: Sequence[BehavioralSnapshot],
    run_dir: Path,
) -> str:
    if events:
        return events[0].run_id
    if snapshots:
        return snapshots[0].run_id
    return run_dir.name


def _agent_ids_from_timeline(timeline: ReconstructedTimeline) -> list[str]:
    ids: set[str] = set()
    for perceptions in timeline.perceptions_by_tick.values():
        ids.update(perceptions.keys())
    for proposals in timeline.proposals_by_tick.values():
        ids.update(proposals.keys())
    for states in timeline.state_snapshots_by_tick.values():
        ids.update(states.keys())
    return sorted(ids)


def _try_load_run_manifest(run_dir: Path) -> RunManifest | None:
    path = run_dir / "run_manifest.json"
    if not path.is_file():
        return None
    raw: Any = json.loads(path.read_text(encoding="utf-8"))
    return RunManifest.model_validate(raw)


def _fingerprint_original_artifacts(run_dir: Path) -> dict[str, bytes]:
    names = (
        "events.jsonl",
        "behavior.jsonl",
        "evaluation.json",
        "run_manifest.json",
        "experiment_manifest.json",
        "cost_logs.csv",
    )
    out: dict[str, bytes] = {}
    for name in names:
        path = run_dir / name
        if path.is_file():
            out[name] = path.read_bytes()
    return out


def _assert_originals_unchanged(
    run_dir: Path,
    before: dict[str, bytes],
) -> None:
    after = _fingerprint_original_artifacts(run_dir)
    if after != before:
        raise RuntimeError("replay mutated original run artifacts")


__all__ = [
    "ReconstructedTimeline",
    "ReplayEngine",
    "ReplayMustNotPlanError",
]
