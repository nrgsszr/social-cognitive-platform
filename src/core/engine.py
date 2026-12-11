"""Cognition-blind 9-phase discrete simulation engine (Phase 5).

Independently usable without controller or CLI. Depends only on protocols,
``EnvironmentAdapter``, ``SimulationConfig``, ledger streams, and the logger.
Writes ``events.jsonl`` and ``behavior.jsonl``; does not write manifests,
``evaluation.json``, or ``cost_logs.csv``.

Planning concurrency / timeout (Option A — supervisor freeze)
-------------------------------------------------------------
``timeout_seconds`` is a **per-agent planning decision deadline**. It covers
both waiting for a free planning slot and execution of synchronous
``PolicyEngine.propose``. It does **not** guarantee that arbitrary synchronous
Python is physically killed.

On deadline expiration the engine commits ``WaitAction`` /
``action_origin="fallback"`` / ``FailureReason.LLM_TIMEOUT`` and continues
phases 4–9 without waiting for any still-running sync call. If ``propose``
was already executing, it remains tracked and continues to occupy a
run-scoped concurrency slot until it returns; its eventual
``ActionProposal`` is discarded permanently and never mutates the committed
fallback or prior tick artifacts.

``max_concurrency`` bounds physically executing ``propose`` calls **across
the run** (persistent semaphore + executor), including timed-out calls that
are still running. A permanently hung call may permanently consume a slot.

Late provider/cost side effects inside an already-running timed-out call may
still occur; Gateway/CostGate remains authoritative for actual usage. The
engine does not suppress real costs.
"""

from __future__ import annotations

import asyncio
import random
import threading
import time
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Sequence

from pydantic import TypeAdapter, ValidationError

from core.config import SimulationConfig
from core.protocols import (
    BehaviorObserver,
    MemoryEngine,
    MetricsEmitter,
    PolicyEngine,
)
from core.schemas import (
    ActionOrigin,
    ActionProposal,
    ActionProposedLog,
    ActionResult,
    ActionValidatedLog,
    ActionExecutedLog,
    AgentState,
    BehavioralSnapshot,
    ExperienceRecord,
    ExecutionOrderLog,
    FailureReason,
    FallbackTriggeredLog,
    MemoryContext,
    MemoryRetrievedLog,
    MemoryStoredLog,
    MetricsEmittedLog,
    PendingExecution,
    Perception,
    PerceptionCollectedLog,
    PhaseName,
    StateSnapshotLog,
    ValidationDecision,
    WaitAction,
    WorldSteppedLog,
)
from environments.base import EnvironmentAdapter
from utils.logger import SimulationLogger

_ACTION_ADAPTER: TypeAdapter[ActionProposal] = TypeAdapter(ActionProposal)

_PHASE_ORDER: tuple[PhaseName, ...] = (
    "collect_perceptions",
    "retrieve_memories",
    "plan_actions",
    "validate_actions",
    "execute_actions",
    "store_memories",
    "observe_behavior",
    "emit_metrics",
    "step_world",
)

_REPLAY_PHASE_ORDER: tuple[PhaseName, ...] = (
    "validate_actions",
    "execute_actions",
    "store_memories",
    "observe_behavior",
    "emit_metrics",
)


@dataclass(frozen=True)
class ExecutionReplayTick:
    """Logged inputs for one deterministic execution-replay tick.

    Phases covered: validate → execute → store → observe → emit.
    Planning and ``step_world`` are intentionally absent.
    """

    tick: int
    perceptions: dict[str, Perception]
    proposals: dict[str, ActionProposal]
    origins: dict[str, ActionOrigin]
    planning_failures: dict[str, FailureReason | None]
    execution_order: list[str]
    pre_states: dict[str, AgentState]
    # Optional original causal IDs keyed by (record_type, agent_id|None).
    original_causal_ids: dict[tuple[str, str | None], str] = field(
        default_factory=dict
    )


class PlanningSchemaError(ValueError):
    """Policy output failed action-schema / contract validation."""


class PlanningRateLimitError(RuntimeError):
    """Planning failed due to rate limiting after retries."""


class PlanningProviderError(RuntimeError):
    """Planning failed due to a provider / gateway error."""


class JsonlMetricsEmitter:
    """MetricsEmitter that appends ``metrics_emitted`` via the simulation logger.

    Does not open ``events.jsonl`` itself — the logger owns the file.
    """

    def __init__(self, logger: SimulationLogger) -> None:
        self._logger = logger

    def emit(
        self,
        payload: dict[str, float],
        *,
        run_id: str,
        tick: int,
        phase: PhaseName,
        agent_id: str | None = None,
    ) -> None:
        self._logger.log_engine_record(
            MetricsEmittedLog(
                causal_trace_id="pending",
                run_id=run_id,
                tick=tick,
                phase=phase,
                sequence_no=0,
                agent_id=agent_id,
                payload=payload,
            )
        )


class SimulationEngine:
    """Synchronous discrete-tick laboratory kernel (9 phases per tick)."""

    def __init__(
        self,
        *,
        run_id: str,
        run_dir: str | Path,
        config: SimulationConfig,
        environment: EnvironmentAdapter,
        memory: MemoryEngine,
        policy: PolicyEngine,
        observer: BehaviorObserver,
        metrics: MetricsEmitter,
        environment_rng: random.Random,
        logger: SimulationLogger | None = None,
    ) -> None:
        self._run_id = run_id
        self._run_dir = Path(run_dir)
        self._config = config
        self._environment = environment
        self._memory = memory
        self._policy = policy
        self._observer = observer
        self._metrics = metrics
        self._environment_rng = environment_rng
        self._logger = logger or SimulationLogger(
            self._run_dir,
            config.logging,
        )
        self._behavior_snapshots: list[BehavioralSnapshot] = []
        # Run-scoped planning capacity (created in ``_arun`` on the event loop).
        self._planning_loop: asyncio.AbstractEventLoop | None = None
        self._planning_semaphore: asyncio.Semaphore | None = None
        self._planning_executor: ThreadPoolExecutor | None = None
        self._deferred_slot_releases = 0
        self._deferred_slot_lock = threading.Lock()
        self._tracked_planning_futures: set[Future[object]] = set()
        self._tracked_futures_lock = threading.Lock()

    @property
    def behavior_snapshots(self) -> list[BehavioralSnapshot]:
        """Snapshots collected during the run (engine-owned serialization)."""
        return list(self._behavior_snapshots)

    @property
    def logger(self) -> SimulationLogger:
        return self._logger

    def run(self) -> None:
        """Run ticks ``0 .. max_ticks-1``. Does not evaluate or write manifests."""
        asyncio.run(self._arun())

    def run_execution_replay(self, ticks: Sequence[ExecutionReplayTick]) -> None:
        """Deterministic execution replay: phases validate→execute→store→observe→emit.

        Does **not** call ``PolicyEngine``, the LLM gateway, redraw
        ``environment_rng``, or run ``step_world``. Restores logged pre-tick
        snapshots and applies proposals in the **logged** execution order.
        """
        for tick_input in ticks:
            self._run_execution_replay_tick(tick_input)

    def _run_execution_replay_tick(self, tick_input: ExecutionReplayTick) -> None:
        tick = tick_input.tick
        agent_ids = sorted(tick_input.perceptions.keys())
        phase_durations_ms: dict[PhaseName, float] = {}

        self._environment.restore_state(tick_input.pre_states)

        t0 = time.perf_counter()
        self._validate_actions(tick, agent_ids, tick_input.proposals)
        phase_durations_ms["validate_actions"] = _elapsed_ms(t0)

        t0 = time.perf_counter()
        results = self._execute_actions_replay(
            tick,
            tick_input.execution_order,
            tick_input.proposals,
            tick_input.origins,
            tick_input.planning_failures,
            tick_input.pre_states,
            tick_input.original_causal_ids,
        )
        phase_durations_ms["execute_actions"] = _elapsed_ms(t0)

        t0 = time.perf_counter()
        self._store_memories(
            tick,
            agent_ids,
            tick_input.perceptions,
            tick_input.proposals,
            results,
        )
        phase_durations_ms["store_memories"] = _elapsed_ms(t0)

        t0 = time.perf_counter()
        self._observe_behavior(
            tick,
            agent_ids,
            tick_input.perceptions,
            tick_input.proposals,
            results,
        )
        phase_durations_ms["observe_behavior"] = _elapsed_ms(t0)

        t0 = time.perf_counter()
        self._emit_metrics_replay(tick, phase_durations_ms)
        phase_durations_ms["emit_metrics"] = _elapsed_ms(t0)
        self._metrics.emit(
            {"duration_ms": phase_durations_ms["emit_metrics"]},
            run_id=self._run_id,
            tick=tick,
            phase="emit_metrics",
        )

    def _execute_actions_replay(
        self,
        tick: int,
        order: Sequence[str],
        proposals: dict[str, ActionProposal],
        origins: dict[str, ActionOrigin],
        planning_failures: dict[str, FailureReason | None],
        pre_states: dict[str, AgentState],
        original_causal_ids: dict[tuple[str, str | None], str],
    ) -> dict[str, ActionResult]:
        """Execute using logged order; never shuffle ``environment_rng``."""
        order_list = list(order)
        order_trace = original_causal_ids.get(("execution_order", None))
        order_record = ExecutionOrderLog(
            causal_trace_id=order_trace or "pending",
            run_id=self._run_id,
            tick=tick,
            phase="execute_actions",
            sequence_no=_sequence_from_trace(order_trace),
            agent_id=None,
            agent_ids=list(order_list),
        )
        self._logger.log_engine_record(
            order_record,
            preserve_causal_identity=order_trace is not None,
        )

        snap_trace = original_causal_ids.get(("state_snapshot", None))
        snap_record = StateSnapshotLog(
            causal_trace_id=snap_trace or "pending",
            run_id=self._run_id,
            tick=tick,
            phase="execute_actions",
            sequence_no=_sequence_from_trace(snap_trace),
            agent_id=None,
            states=dict(pre_states),
        )
        self._logger.log_engine_record(
            snap_record,
            preserve_causal_identity=snap_trace is not None,
        )

        pending: list[PendingExecution] = []
        for agent_id in order_list:
            pending.append(
                PendingExecution(
                    proposed_action=proposals[agent_id],
                    action_origin=origins[agent_id],
                    planning_failure_reason=planning_failures[agent_id],
                )
            )

        results = self._environment.execute_actions(pending, tick)
        for agent_id in order_list:
            exec_trace = original_causal_ids.get(("action_executed", agent_id))
            record = ActionExecutedLog(
                causal_trace_id=exec_trace or "pending",
                run_id=self._run_id,
                tick=tick,
                phase="execute_actions",
                sequence_no=_sequence_from_trace(exec_trace),
                agent_id=agent_id,
                action_result=results[agent_id],
            )
            self._logger.log_engine_record(
                record,
                preserve_causal_identity=exec_trace is not None,
            )
        return results

    def _emit_metrics_replay(
        self,
        tick: int,
        phase_durations_ms: dict[PhaseName, float],
    ) -> None:
        for phase in _REPLAY_PHASE_ORDER:
            if phase == "emit_metrics":
                continue
            duration = phase_durations_ms[phase]
            self._metrics.emit(
                {"duration_ms": duration},
                run_id=self._run_id,
                tick=tick,
                phase=phase,
            )

    async def _arun(self) -> None:
        self._planning_loop = asyncio.get_running_loop()
        self._planning_semaphore = asyncio.Semaphore(self._config.max_concurrency)
        self._planning_executor = ThreadPoolExecutor(
            max_workers=self._config.max_concurrency,
            thread_name_prefix="plan_actions",
        )
        try:
            for tick in range(self._config.max_ticks):
                await self._run_tick(tick)
        finally:
            # Do not wait for timed-out / hung workers — Option A tick liveness.
            self._planning_executor.shutdown(wait=False)
            self._planning_executor = None
            self._planning_semaphore = None
            self._planning_loop = None

    async def _run_tick(self, tick: int) -> None:
        phase_durations_ms: dict[PhaseName, float] = {}

        t0 = time.perf_counter()
        perceptions = self._collect_perceptions(tick)
        phase_durations_ms["collect_perceptions"] = _elapsed_ms(t0)

        agent_ids = sorted(perceptions.keys())

        t0 = time.perf_counter()
        memories = self._retrieve_memories(tick, agent_ids, perceptions)
        phase_durations_ms["retrieve_memories"] = _elapsed_ms(t0)

        t0 = time.perf_counter()
        proposals, origins, planning_failures = await self._plan_actions(
            tick, agent_ids, perceptions, memories
        )
        phase_durations_ms["plan_actions"] = _elapsed_ms(t0)

        t0 = time.perf_counter()
        decisions = self._validate_actions(tick, agent_ids, proposals)
        phase_durations_ms["validate_actions"] = _elapsed_ms(t0)
        del decisions  # logged; adapter re-validates during execute

        t0 = time.perf_counter()
        results = self._execute_actions(
            tick, agent_ids, proposals, origins, planning_failures
        )
        phase_durations_ms["execute_actions"] = _elapsed_ms(t0)

        t0 = time.perf_counter()
        self._store_memories(tick, agent_ids, perceptions, proposals, results)
        phase_durations_ms["store_memories"] = _elapsed_ms(t0)

        t0 = time.perf_counter()
        self._observe_behavior(tick, agent_ids, perceptions, proposals, results)
        phase_durations_ms["observe_behavior"] = _elapsed_ms(t0)

        t0 = time.perf_counter()
        self._emit_metrics(tick, phase_durations_ms)
        phase_durations_ms["emit_metrics"] = _elapsed_ms(t0)
        self._metrics.emit(
            {"duration_ms": phase_durations_ms["emit_metrics"]},
            run_id=self._run_id,
            tick=tick,
            phase="emit_metrics",
        )

        t0 = time.perf_counter()
        self._step_world(tick)
        phase_durations_ms["step_world"] = _elapsed_ms(t0)
        self._metrics.emit(
            {"duration_ms": phase_durations_ms["step_world"]},
            run_id=self._run_id,
            tick=tick,
            phase="step_world",
        )

    def _flush_deferred_slot_releases(self) -> None:
        """Apply slot releases that completed after the event loop was unavailable."""
        assert self._planning_semaphore is not None
        with self._deferred_slot_lock:
            n = self._deferred_slot_releases
            self._deferred_slot_releases = 0
        for _ in range(n):
            self._planning_semaphore.release()

    def _release_planning_slot(self) -> None:
        """Release one planning permit (thread-safe w.r.t. worker callbacks)."""
        loop = self._planning_loop
        sem = self._planning_semaphore
        if sem is None:
            return
        if loop is not None and loop.is_running():
            loop.call_soon_threadsafe(sem.release)
            return
        with self._deferred_slot_lock:
            self._deferred_slot_releases += 1

    def _track_planning_future(self, fut: Future[object]) -> None:
        with self._tracked_futures_lock:
            self._tracked_planning_futures.add(fut)

        def _untrack(done: Future[object]) -> None:
            with self._tracked_futures_lock:
                self._tracked_planning_futures.discard(done)

        fut.add_done_callback(_untrack)

    def _discard_late_planning_result(self, fut: Future[object]) -> None:
        """Swallow late propose outcomes; always release the occupied slot."""
        try:
            if not fut.cancelled():
                _ = fut.result()
        except Exception:  # noqa: BLE001 — late failures do not affect the tick
            pass
        finally:
            self._release_planning_slot()

    # -- phases ---------------------------------------------------------------

    def _collect_perceptions(self, tick: int) -> dict[str, Perception]:
        perceptions = self._environment.collect_perceptions(tick)
        for agent_id in sorted(perceptions.keys()):
            self._logger.log_engine_record(
                PerceptionCollectedLog(
                    causal_trace_id="pending",
                    run_id=self._run_id,
                    tick=tick,
                    phase="collect_perceptions",
                    sequence_no=0,
                    agent_id=agent_id,
                    perception=perceptions[agent_id],
                )
            )
        return perceptions

    def _retrieve_memories(
        self,
        tick: int,
        agent_ids: Sequence[str],
        perceptions: dict[str, Perception],
    ) -> dict[str, MemoryContext]:
        memories: dict[str, MemoryContext] = {}
        for agent_id in agent_ids:
            memory = self._memory.retrieve(agent_id, perceptions[agent_id], tick)
            memories[agent_id] = memory
            self._logger.log_engine_record(
                MemoryRetrievedLog(
                    causal_trace_id="pending",
                    run_id=self._run_id,
                    tick=tick,
                    phase="retrieve_memories",
                    sequence_no=0,
                    agent_id=agent_id,
                    memory=memory,
                )
            )
        return memories

    async def _plan_actions(
        self,
        tick: int,
        agent_ids: Sequence[str],
        perceptions: dict[str, Perception],
        memories: dict[str, MemoryContext],
    ) -> tuple[
        dict[str, ActionProposal],
        dict[str, ActionOrigin],
        dict[str, FailureReason | None],
    ]:
        """Plan under run-scoped ``max_concurrency`` with per-agent deadlines.

        Does **not** drain timed-out workers before returning (Option A).
        """
        assert self._planning_semaphore is not None
        assert self._planning_executor is not None
        assert self._planning_loop is not None
        loop = self._planning_loop
        semaphore = self._planning_semaphore
        executor = self._planning_executor
        timeout = self._config.timeout_seconds
        self._flush_deferred_slot_releases()

        async def _one(
            agent_id: str,
        ) -> tuple[str, ActionProposal, ActionOrigin, FailureReason | None]:
            deadline = time.monotonic() + timeout
            remaining = deadline - time.monotonic()
            if remaining <= 0.0:
                return (
                    agent_id,
                    WaitAction(agent_id=agent_id),
                    "fallback",
                    FailureReason.LLM_TIMEOUT,
                )
            try:
                await asyncio.wait_for(semaphore.acquire(), timeout=remaining)
            except asyncio.TimeoutError:
                # Deadline expired while waiting for capacity — never submit.
                return (
                    agent_id,
                    WaitAction(agent_id=agent_id),
                    "fallback",
                    FailureReason.LLM_TIMEOUT,
                )

            remaining = deadline - time.monotonic()
            if remaining <= 0.0:
                semaphore.release()
                return (
                    agent_id,
                    WaitAction(agent_id=agent_id),
                    "fallback",
                    FailureReason.LLM_TIMEOUT,
                )

            cf_future: Future[object] = executor.submit(
                self._policy.propose,
                agent_id,
                perceptions[agent_id],
                memories[agent_id],
                tick,
            )
            self._track_planning_future(cf_future)
            try:
                raw = await asyncio.wait_for(
                    asyncio.wrap_future(cf_future, loop=loop),
                    timeout=remaining,
                )
                proposal = _coerce_proposal(agent_id, raw)
                semaphore.release()
                return agent_id, proposal, "policy", None
            except Exception as exc:  # noqa: BLE001 — typed planning boundary
                reason = classify_planning_failure(exc)
                if cf_future.done():
                    try:
                        if not cf_future.cancelled():
                            _ = cf_future.result()
                    except Exception:  # noqa: BLE001
                        pass
                    semaphore.release()
                else:
                    cf_future.add_done_callback(
                        lambda done: self._discard_late_planning_result(done)
                    )
                return agent_id, WaitAction(agent_id=agent_id), "fallback", reason

        outcomes = await asyncio.gather(*[_one(agent_id) for agent_id in agent_ids])
        # Intentionally no drain / no executor.shutdown here — chain continues.

        proposals: dict[str, ActionProposal] = {}
        origins: dict[str, ActionOrigin] = {}
        planning_failures: dict[str, FailureReason | None] = {}

        by_agent: dict[
            str,
            tuple[ActionProposal, ActionOrigin, FailureReason | None],
        ] = {
            agent_id: (proposal, origin, failure)
            for agent_id, proposal, origin, failure in outcomes
        }
        for agent_id in agent_ids:
            proposal, origin, failure = by_agent[agent_id]
            proposals[agent_id] = proposal
            origins[agent_id] = origin
            planning_failures[agent_id] = failure

            self._logger.log_engine_record(
                ActionProposedLog(
                    causal_trace_id="pending",
                    run_id=self._run_id,
                    tick=tick,
                    phase="plan_actions",
                    sequence_no=0,
                    agent_id=agent_id,
                    proposed_action=proposal,
                )
            )
            if origin == "fallback":
                assert failure is not None
                self._logger.log_engine_record(
                    FallbackTriggeredLog(
                        causal_trace_id="pending",
                        run_id=self._run_id,
                        tick=tick,
                        phase="plan_actions",
                        sequence_no=0,
                        agent_id=agent_id,
                        failure_reason=failure,
                    )
                )

        return proposals, origins, planning_failures

    def _validate_actions(
        self,
        tick: int,
        agent_ids: Sequence[str],
        proposals: dict[str, ActionProposal],
    ) -> dict[str, ValidationDecision]:
        states = self._environment.get_agent_states()
        decisions: dict[str, ValidationDecision] = {}
        for agent_id in agent_ids:
            decision = self._environment.validate_action(
                proposals[agent_id],
                states[agent_id],
            )
            decisions[agent_id] = decision
            self._logger.log_engine_record(
                ActionValidatedLog(
                    causal_trace_id="pending",
                    run_id=self._run_id,
                    tick=tick,
                    phase="validate_actions",
                    sequence_no=0,
                    agent_id=agent_id,
                    decision=decision,
                )
            )
        return decisions

    def _execute_actions(
        self,
        tick: int,
        agent_ids: Sequence[str],
        proposals: dict[str, ActionProposal],
        origins: dict[str, ActionOrigin],
        planning_failures: dict[str, FailureReason | None],
    ) -> dict[str, ActionResult]:
        order = list(agent_ids)
        self._environment_rng.shuffle(order)

        self._logger.log_engine_record(
            ExecutionOrderLog(
                causal_trace_id="pending",
                run_id=self._run_id,
                tick=tick,
                phase="execute_actions",
                sequence_no=0,
                agent_id=None,
                agent_ids=list(order),
            )
        )

        pre_states = self._environment.snapshot_state()
        self._logger.log_engine_record(
            StateSnapshotLog(
                causal_trace_id="pending",
                run_id=self._run_id,
                tick=tick,
                phase="execute_actions",
                sequence_no=0,
                agent_id=None,
                states=pre_states,
            )
        )

        pending: list[PendingExecution] = []
        for agent_id in order:
            pending.append(
                PendingExecution(
                    proposed_action=proposals[agent_id],
                    action_origin=origins[agent_id],
                    planning_failure_reason=planning_failures[agent_id],
                )
            )

        results = self._environment.execute_actions(pending, tick)
        for agent_id in order:
            self._logger.log_engine_record(
                ActionExecutedLog(
                    causal_trace_id="pending",
                    run_id=self._run_id,
                    tick=tick,
                    phase="execute_actions",
                    sequence_no=0,
                    agent_id=agent_id,
                    action_result=results[agent_id],
                )
            )
        return results

    def _store_memories(
        self,
        tick: int,
        agent_ids: Sequence[str],
        perceptions: dict[str, Perception],
        proposals: dict[str, ActionProposal],
        results: dict[str, ActionResult],
    ) -> None:
        for agent_id in agent_ids:
            record = ExperienceRecord(
                agent_id=agent_id,
                tick=tick,
                perception=perceptions[agent_id],
                proposed_action=proposals[agent_id],
                action_result=results[agent_id],
            )
            self._memory.store(record)
            self._logger.log_engine_record(
                MemoryStoredLog(
                    causal_trace_id="pending",
                    run_id=self._run_id,
                    tick=tick,
                    phase="store_memories",
                    sequence_no=0,
                    agent_id=agent_id,
                    record=record,
                )
            )

    def _observe_behavior(
        self,
        tick: int,
        agent_ids: Sequence[str],
        perceptions: dict[str, Perception],
        proposals: dict[str, ActionProposal],
        results: dict[str, ActionResult],
    ) -> None:
        for agent_id in agent_ids:
            snapshot = self._observer.observe(
                self._run_id,
                perceptions[agent_id],
                proposals[agent_id],
                results[agent_id],
            )
            self._behavior_snapshots.append(snapshot)
            self._logger.write_behavior_snapshot(snapshot)

    def _emit_metrics(
        self,
        tick: int,
        phase_durations_ms: dict[PhaseName, float],
    ) -> None:
        for phase in _PHASE_ORDER:
            if phase in ("emit_metrics", "step_world"):
                continue
            duration = phase_durations_ms[phase]
            payload: dict[str, float] = {"duration_ms": duration}
            self._metrics.emit(
                payload,
                run_id=self._run_id,
                tick=tick,
                phase=phase,
            )

    def _step_world(self, tick: int) -> None:
        delta = self._environment.step_world(tick)
        self._logger.log_engine_record(
            WorldSteppedLog(
                causal_trace_id="pending",
                run_id=self._run_id,
                tick=tick,
                phase="step_world",
                sequence_no=0,
                agent_id=None,
                delta=delta,
            )
        )


def classify_planning_failure(exc: BaseException) -> FailureReason:
    """Map a planning-boundary exception to a closed ``FailureReason``."""
    if isinstance(exc, (asyncio.TimeoutError, TimeoutError)):
        return FailureReason.LLM_TIMEOUT
    if isinstance(exc, (PlanningSchemaError, ValidationError)):
        return FailureReason.SCHEMA_ERROR
    if isinstance(exc, PlanningRateLimitError):
        return FailureReason.RATE_LIMIT
    if isinstance(exc, PlanningProviderError):
        return FailureReason.PROVIDER_ERROR

    name = type(exc).__name__
    if name in {"LLMTimeoutError"}:
        return FailureReason.LLM_TIMEOUT
    if name in {"RateLimitError"}:
        return FailureReason.RATE_LIMIT
    if name in {"ProviderError", "ModelNotAllowedError", "CostBudgetExceededError"}:
        return FailureReason.PROVIDER_ERROR
    return FailureReason.PROVIDER_ERROR


def _coerce_proposal(agent_id: str, raw: object) -> ActionProposal:
    try:
        proposal = _ACTION_ADAPTER.validate_python(raw)
    except ValidationError as exc:
        raise PlanningSchemaError(str(exc)) from exc
    if proposal.agent_id != agent_id:
        raise PlanningSchemaError(
            f"proposal agent_id {proposal.agent_id!r} != {agent_id!r}"
        )
    return proposal


def _elapsed_ms(start: float) -> float:
    return (time.perf_counter() - start) * 1000.0


def _sequence_from_trace(trace: str | None) -> int:
    if not trace or trace == "pending":
        return 0
    try:
        return int(trace.rsplit(":", 1)[-1])
    except ValueError:
        return 0


__all__ = [
    "ExecutionReplayTick",
    "JsonlMetricsEmitter",
    "PlanningProviderError",
    "PlanningRateLimitError",
    "PlanningSchemaError",
    "SimulationEngine",
    "classify_planning_failure",
]
