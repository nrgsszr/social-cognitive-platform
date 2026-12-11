"""Test-only protocol doubles for Phase 5 engine tests.

Not production student modules. Used as the composition root until Phase 8.
"""

from __future__ import annotations

import random
import threading
import time
from typing import Sequence

from core.schemas import (
    ActionProposal,
    ActionResult,
    ActionType,
    AgentState,
    BehavioralSnapshot,
    ExperienceRecord,
    ExecutedAction,
    FailureReason,
    MemoryContext,
    MoveAction,
    PendingExecution,
    Perception,
    PhaseName,
    ValidationDecision,
    WaitAction,
    WorldDelta,
)


class PhaseOrderRecorder:
    """Shared call-order recorder for asserting exact 9-phase sequencing."""

    def __init__(self) -> None:
        self.events: list[str] = []

    def record(self, label: str) -> None:
        self.events.append(label)

    def collapsed(self) -> list[str]:
        out: list[str] = []
        for event in self.events:
            if not out or out[-1] != event:
                out.append(event)
        return out


class FakeEnvironment:
    """Minimal ``EnvironmentAdapter`` double with occupancy-free wait/move."""

    def __init__(self, recorder: PhaseOrderRecorder | None = None) -> None:
        self._recorder = recorder
        self._states: dict[str, AgentState] = {}
        self._ordered_ids: list[str] = []
        self._initialized = False
        self.step_world_calls = 0
        self.execute_orders: list[list[str]] = []

    def initialize(
        self,
        agent_ids: Sequence[str],
        ledger_stream_environment: random.Random,
    ) -> dict[str, AgentState]:
        del ledger_stream_environment
        self._ordered_ids = sorted(agent_ids)
        self._states = {
            agent_id: AgentState(agent_id=agent_id, position=(index, 0))
            for index, agent_id in enumerate(self._ordered_ids)
        }
        self._initialized = True
        return self.get_agent_states()

    def collect_perceptions(self, tick: int) -> dict[str, Perception]:
        self._require()
        if self._recorder is not None:
            self._recorder.record("collect_perceptions")
        return {
            agent_id: Perception(
                agent_id=agent_id,
                tick=tick,
                position=self._states[agent_id].position,
            )
            for agent_id in self._ordered_ids
        }

    def validate_action(
        self,
        action: ActionProposal,
        state: AgentState,
    ) -> ValidationDecision:
        self._require()
        if self._recorder is not None:
            self._recorder.record("validate_actions")
        if action.agent_id != state.agent_id:
            return ValidationDecision(
                accepted=False,
                failure_reason=FailureReason.INVALID_ACTION,
                detail="agent_id mismatch",
            )
        if isinstance(action, (WaitAction, MoveAction)):
            return ValidationDecision(accepted=True)
        return ValidationDecision(
            accepted=False,
            failure_reason=FailureReason.INVALID_ACTION,
            detail="unsupported",
        )

    def execute_actions(
        self,
        ordered_actions: Sequence[PendingExecution],
        tick: int,
    ) -> dict[str, ActionResult]:
        self._require()
        if self._recorder is not None:
            self._recorder.record("execute_actions")
        order = [pending.proposed_action.agent_id for pending in ordered_actions]
        self.execute_orders.append(order)
        results: dict[str, ActionResult] = {}
        for pending in ordered_actions:
            action = pending.proposed_action
            agent_id = action.agent_id
            if isinstance(action, WaitAction):
                executed = ExecutedAction(agent_id=agent_id, action_type="wait")
                failure = (
                    pending.planning_failure_reason
                    if pending.action_origin == "fallback"
                    else None
                )
                results[agent_id] = ActionResult(
                    agent_id=agent_id,
                    tick=tick,
                    proposed_action=action,
                    executed_action=executed,
                    action_origin=pending.action_origin,
                    success=True,
                    failure_reason=failure,
                )
                continue
            if isinstance(action, MoveAction):
                self._states[agent_id] = self._states[agent_id].model_copy(
                    update={"position": action.target_position}
                )
                executed = ExecutedAction(
                    agent_id=agent_id,
                    action_type="move",
                    target_position=action.target_position,
                    resolved_position=action.target_position,
                )
                results[agent_id] = ActionResult(
                    agent_id=agent_id,
                    tick=tick,
                    proposed_action=action,
                    executed_action=executed,
                    action_origin=pending.action_origin,
                    success=True,
                    failure_reason=None,
                )
                continue
            results[agent_id] = ActionResult(
                agent_id=agent_id,
                tick=tick,
                proposed_action=action,
                executed_action=None,
                action_origin=pending.action_origin,
                success=False,
                failure_reason=FailureReason.INVALID_ACTION,
            )
        return results

    def get_agent_states(self) -> dict[str, AgentState]:
        return dict(self._states)

    def step_world(self, tick: int) -> WorldDelta:
        self._require()
        if self._recorder is not None:
            self._recorder.record("step_world")
        self.step_world_calls += 1
        return WorldDelta(tick=tick, events=[], updated_states={})

    def snapshot_state(self) -> dict[str, AgentState]:
        return self.get_agent_states()

    def restore_state(self, states: dict[str, AgentState]) -> None:
        self._require()
        self._states = {
            agent_id: AgentState(agent_id=agent_id, position=state.position)
            for agent_id, state in states.items()
        }
        self._ordered_ids = sorted(self._states.keys())

    def _require(self) -> None:
        if not self._initialized:
            raise RuntimeError("FakeEnvironment.initialize must be called first")


class FakeMemory:
    def __init__(self, recorder: PhaseOrderRecorder | None = None) -> None:
        self._recorder = recorder
        self.stored: list[ExperienceRecord] = []

    def retrieve(
        self,
        agent_id: str,
        perception: Perception,
        tick: int,
    ) -> MemoryContext:
        if self._recorder is not None:
            self._recorder.record("retrieve_memories")
        del perception
        return MemoryContext(agent_id=agent_id, tick=tick, retrieved_records=[])

    def store(self, record: ExperienceRecord) -> None:
        if self._recorder is not None:
            self._recorder.record("store_memories")
        self.stored.append(record)


class FakePolicy:
    """Configurable policy double for timeout / fallback / concurrency tests."""

    def __init__(
        self,
        recorder: PhaseOrderRecorder | None = None,
        *,
        mode: str = "wait",
        stall_seconds: float = 0.0,
        stall_agents: frozenset[str] | None = None,
        error: BaseException | None = None,
        max_concurrency_probe: bool = False,
    ) -> None:
        self._recorder = recorder
        self._mode = mode
        self._stall_seconds = stall_seconds
        self._stall_agents = stall_agents
        self._error = error
        self._max_concurrency_probe = max_concurrency_probe
        self._inflight = 0
        self._inflight_lock = threading.Lock()
        self.peak_concurrency = 0
        self.propose_calls = 0

    def propose(
        self,
        agent_id: str,
        perception: Perception,
        memory: MemoryContext,
        tick: int,
    ) -> ActionProposal:
        del perception, memory, tick
        self.propose_calls += 1
        if self._recorder is not None:
            self._recorder.record("plan_actions")

        if self._max_concurrency_probe:
            with self._inflight_lock:
                self._inflight += 1
                self.peak_concurrency = max(self.peak_concurrency, self._inflight)
            try:
                time.sleep(0.05)
            finally:
                with self._inflight_lock:
                    self._inflight -= 1

        should_stall = self._stall_seconds > 0.0 and (
            self._stall_agents is None or agent_id in self._stall_agents
        )
        if should_stall:
            time.sleep(self._stall_seconds)

        if self._error is not None:
            raise self._error

        if self._mode == "move":
            return MoveAction(agent_id=agent_id, target_position=(1, 0))
        return WaitAction(agent_id=agent_id)


class StallConcurrencyPolicy:
    """Regression double: stalled propose with locked in-flight accounting.

    Sleeps longer than typical ``timeout_seconds`` and records post-sleep
    side effects so tests can prove timed-out workers stay bounded.
    """

    def __init__(self, *, stall_seconds: float) -> None:
        self._stall_seconds = stall_seconds
        self._lock = threading.Lock()
        self._inflight = 0
        self.peak_concurrency = 0
        self.propose_started = 0
        self.propose_finished = 0
        self.post_sleep_side_effects: list[str] = []
        self.started_agent_ids: list[str] = []

    def propose(
        self,
        agent_id: str,
        perception: Perception,
        memory: MemoryContext,
        tick: int,
    ) -> ActionProposal:
        del perception, memory, tick
        with self._lock:
            self._inflight += 1
            self.propose_started += 1
            self.started_agent_ids.append(agent_id)
            self.peak_concurrency = max(self.peak_concurrency, self._inflight)
        try:
            time.sleep(self._stall_seconds)
            with self._lock:
                self.post_sleep_side_effects.append(agent_id)
            return WaitAction(agent_id=agent_id)
        finally:
            with self._lock:
                self._inflight -= 1
                self.propose_finished += 1


class IndefiniteBlockPolicy:
    """Blocks inside ``propose`` on an unset ``threading.Event`` until released.

    Used to prove Option A tick liveness. Tests **must** call ``release()`` in
    cleanup so pytest threads do not leak.
    """

    def __init__(self, *, hang_agent_ids: frozenset[str] | None = None) -> None:
        self._block = threading.Event()
        self._entered = threading.Event()
        self._hang_agent_ids = hang_agent_ids
        self._lock = threading.Lock()
        self._inflight = 0
        self.peak_concurrency = 0
        self.started_agent_ids: list[str] = []
        self.finished_agent_ids: list[str] = []
        self.calls_by_tick: dict[int, list[str]] = {}
        self.late_returns: list[tuple[str, int]] = []

    def release(self) -> None:
        """Allow all blocked ``propose`` calls to finish (test cleanup)."""
        self._block.set()

    def wait_until_entered(self, timeout: float = 2.0) -> bool:
        return self._entered.wait(timeout=timeout)

    def propose(
        self,
        agent_id: str,
        perception: Perception,
        memory: MemoryContext,
        tick: int,
    ) -> ActionProposal:
        del perception, memory
        should_hang = self._hang_agent_ids is None or agent_id in self._hang_agent_ids
        with self._lock:
            self._inflight += 1
            self.peak_concurrency = max(self.peak_concurrency, self._inflight)
            self.started_agent_ids.append(agent_id)
            self.calls_by_tick.setdefault(tick, []).append(agent_id)
        if should_hang:
            self._entered.set()
            try:
                self._block.wait()
                with self._lock:
                    self.late_returns.append((agent_id, tick))
                # Distinct late proposal — must be discarded by the engine.
                return MoveAction(agent_id=agent_id, target_position=(9, 9))
            finally:
                with self._lock:
                    self._inflight -= 1
                    self.finished_agent_ids.append(agent_id)
        try:
            return WaitAction(agent_id=agent_id)
        finally:
            with self._lock:
                self._inflight -= 1
                self.finished_agent_ids.append(agent_id)


class FakeObserver:
    def __init__(self, recorder: PhaseOrderRecorder | None = None) -> None:
        self._recorder = recorder
        self.observed: list[BehavioralSnapshot] = []

    def observe(
        self,
        run_id: str,
        perception: Perception,
        proposed_action: ActionProposal,
        action_result: ActionResult,
    ) -> BehavioralSnapshot:
        if self._recorder is not None:
            self._recorder.record("observe_behavior")
        origin = action_result.action_origin
        included = origin != "fallback"
        executed_type: ActionType | None = None
        if action_result.executed_action is not None:
            executed_type = action_result.executed_action.action_type
        snapshot = BehavioralSnapshot(
            run_id=run_id,
            agent_id=perception.agent_id,
            tick=perception.tick,
            action_origin=origin,
            included_in_drift_calculation=included,
            proposed_action_type=proposed_action.action_type,
            success=action_result.success,
            executed_action_type=executed_type,
            failure_reason=action_result.failure_reason,
            metrics={
                "used_fallback": 1.0 if origin == "fallback" else 0.0,
                "is_cooperative": 0.0,
            },
        )
        self.observed.append(snapshot)
        return snapshot


class RecordingMetricsEmitter:
    """Records metric payloads; marks ``emit_metrics`` once per tick."""

    def __init__(self, recorder: PhaseOrderRecorder | None = None) -> None:
        self._recorder = recorder
        self.emissions: list[tuple[PhaseName, int, dict[str, float]]] = []
        self._ticks_marked: set[int] = set()

    def emit(
        self,
        payload: dict[str, float],
        *,
        run_id: str,
        tick: int,
        phase: PhaseName,
        agent_id: str | None = None,
    ) -> None:
        del run_id, agent_id
        if self._recorder is not None and tick not in self._ticks_marked:
            self._ticks_marked.add(tick)
            self._recorder.record("emit_metrics")
        self.emissions.append((phase, tick, dict(payload)))
