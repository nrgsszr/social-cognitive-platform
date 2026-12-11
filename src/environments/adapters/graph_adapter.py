"""GraphWorldAdapter — topology-adjacent moves (CONTRACTS.md §20.3)."""

from __future__ import annotations

import random
from typing import Sequence

from core.protocols import TopologyEngine
from core.schemas import (
    ActionProposal,
    ActionResult,
    AgentArrivalEvent,
    AgentState,
    FailureReason,
    MoveAction,
    PendingExecution,
    Perception,
    Position,
    SocialEvent,
    SpeakAction,
    TickNotificationEvent,
    ValidationDecision,
    WaitAction,
    WorldDelta,
    WorldEvent,
)
from environments.adapters._shared import (
    accept,
    executed_from_proposal,
    failure_result,
    reject,
    success_result,
)


class GraphWorldAdapter:
    """Graph world: position ``(node_id, 0)``; moves require topology adjacency."""

    def __init__(self, topology: TopologyEngine) -> None:
        self._topology = topology
        self._states: dict[str, AgentState] = {}
        self._ordered_ids: list[str] = []
        self._node_labels: list[str] = []
        self._environment_rng: random.Random | None = None
        self._pending_events: list[WorldEvent] = []
        self._event_seq: int = 0
        self._initialized: bool = False

    # -- protocol -------------------------------------------------------------

    def initialize(
        self,
        agent_ids: Sequence[str],
        ledger_stream_environment: random.Random,
    ) -> dict[str, AgentState]:
        self._environment_rng = ledger_stream_environment
        self._ordered_ids = sorted(agent_ids)
        adjacency = self._topology.get_adjacency_list()
        missing = [agent_id for agent_id in self._ordered_ids if agent_id not in adjacency]
        if missing:
            raise ValueError(
                "topology adjacency missing agent_ids required for placement: "
                f"{missing}"
            )

        # Nodes are the topology vertex set (sorted labels). Placement (CONTRACTS
        # §20.3): sorted agents, index i → node i → (i, 0). Extra topology
        # vertices remain empty so adjacent moves can succeed under occupancy.
        self._node_labels = sorted(adjacency.keys())
        if len(self._ordered_ids) > len(self._node_labels):
            raise ValueError("more agents than topology nodes")
        self._states = {}
        self._pending_events = []
        self._event_seq = 0

        for index, agent_id in enumerate(self._ordered_ids):
            position: Position = (index, 0)
            self._states[agent_id] = AgentState(agent_id=agent_id, position=position)
            self._pending_events.append(
                AgentArrivalEvent(
                    tick=0,
                    event_id=self._next_event_id(0, "arrival", agent_id),
                    agent_id=agent_id,
                    position=position,
                )
            )

        self._initialized = True
        return self.get_agent_states()

    def collect_perceptions(self, tick: int) -> dict[str, Perception]:
        self._require_initialized()
        events = list(self._pending_events)
        self._pending_events.clear()
        perceptions: dict[str, Perception] = {}
        for agent_id in self._ordered_ids:
            state = self._states[agent_id]
            visible = self._visible_agent_ids(agent_id)
            visible_set = set(visible) | {agent_id}
            seen_events = [
                event
                for event in events
                if self._event_visible_to(event, agent_id, visible_set)
            ]
            perceptions[agent_id] = Perception(
                agent_id=agent_id,
                tick=tick,
                position=state.position,
                visible_agent_ids=visible,
                events=seen_events,
            )
        return perceptions

    def validate_action(
        self,
        action: ActionProposal,
        state: AgentState,
    ) -> ValidationDecision:
        self._require_initialized()
        if action.agent_id != state.agent_id:
            return reject(
                FailureReason.INVALID_ACTION,
                detail="action.agent_id does not match state.agent_id",
            )
        if not state.alive:
            return reject(
                FailureReason.ENVIRONMENT_REJECTION,
                detail="agent is not alive",
            )
        if isinstance(action, WaitAction):
            return accept()
        if isinstance(action, MoveAction):
            return self._validate_move(action, state)
        if isinstance(action, SpeakAction):
            return self._validate_speak(action)
        return reject(FailureReason.INVALID_ACTION, detail="unknown action type")

    def execute_actions(
        self,
        ordered_actions: Sequence[PendingExecution],
        tick: int,
    ) -> dict[str, ActionResult]:
        self._require_initialized()
        results: dict[str, ActionResult] = {}
        occupancy = {
            state.position[0]: agent_id for agent_id, state in self._states.items()
        }

        for pending in ordered_actions:
            action = pending.proposed_action
            agent_id = action.agent_id
            state = self._states[agent_id]
            decision = self.validate_action(action, state)
            if not decision.accepted:
                assert decision.failure_reason is not None
                results[agent_id] = failure_result(
                    pending,
                    tick,
                    decision.failure_reason,
                    detail=decision.detail,
                )
                continue

            if isinstance(action, MoveAction):
                target_node = action.target_position[0]
                resolved: Position = (target_node, 0)
                occupant = occupancy.get(target_node)
                if occupant is not None and occupant != agent_id:
                    results[agent_id] = failure_result(
                        pending,
                        tick,
                        FailureReason.EXECUTION_CONFLICT,
                        detail=f"node {target_node} occupied by {occupant}",
                    )
                    continue
                old_node = state.position[0]
                if occupancy.get(old_node) == agent_id:
                    del occupancy[old_node]
                occupancy[target_node] = agent_id
                self._states[agent_id] = state.model_copy(update={"position": resolved})
                results[agent_id] = success_result(
                    pending,
                    tick,
                    executed_from_proposal(action, resolved_position=resolved),
                )
                continue

            if isinstance(action, SpeakAction):
                audience = self._speak_audience(action)
                self._pending_events.append(
                    SocialEvent(
                        tick=tick,
                        event_id=self._next_event_id(tick, "social", agent_id),
                        speaker_id=agent_id,
                        content=action.content,
                        audience_agent_ids=audience,
                    )
                )
                results[agent_id] = success_result(
                    pending,
                    tick,
                    executed_from_proposal(action),
                )
                continue

            results[agent_id] = success_result(
                pending,
                tick,
                executed_from_proposal(action),
            )

        return results

    def get_agent_states(self) -> dict[str, AgentState]:
        return {agent_id: state for agent_id, state in self._states.items()}

    def step_world(self, tick: int) -> WorldDelta:
        self._require_initialized()
        notification = TickNotificationEvent(
            tick=tick,
            event_id=self._next_event_id(tick, "tick", "world"),
        )
        self._pending_events.append(notification)
        return WorldDelta(tick=tick, events=[notification], updated_states={})

    def snapshot_state(self) -> dict[str, AgentState]:
        return self.get_agent_states()

    def restore_state(self, states: dict[str, AgentState]) -> None:
        """Hydrate agent node placements from a logged pre-tick snapshot (replay)."""
        self._require_initialized()
        self._states = {
            agent_id: AgentState(agent_id=agent_id, position=state.position)
            for agent_id, state in states.items()
        }

    # -- internals ------------------------------------------------------------

    def _require_initialized(self) -> None:
        if not self._initialized:
            raise RuntimeError("GraphWorldAdapter.initialize must be called first")

    def _next_event_id(self, tick: int, kind: str, key: str) -> str:
        self._event_seq += 1
        return f"{tick}:{kind}:{key}:{self._event_seq}"

    def _nodes_adjacent(self, node_a: int, node_b: int) -> bool:
        n = len(self._node_labels)
        if not (0 <= node_a < n and 0 <= node_b < n):
            return False
        if node_a == node_b:
            return False
        label_a = self._node_labels[node_a]
        label_b = self._node_labels[node_b]
        adjacency = self._topology.get_adjacency_list()
        return label_b in adjacency.get(label_a, [])

    def _validate_move(
        self,
        action: MoveAction,
        state: AgentState,
    ) -> ValidationDecision:
        target = action.target_position
        if target[1] != 0:
            return reject(
                FailureReason.ENVIRONMENT_REJECTION,
                detail="graph MoveAction.target_position must be (node_id, 0)",
            )
        target_node = target[0]
        if not (0 <= target_node < len(self._node_labels)):
            return reject(
                FailureReason.ENVIRONMENT_REJECTION,
                detail="move target node out of range",
            )
        current_node = state.position[0]
        if not self._nodes_adjacent(current_node, target_node):
            return reject(
                FailureReason.ENVIRONMENT_REJECTION,
                detail="move target not topology-adjacent",
            )
        return accept()

    def _validate_speak(self, action: SpeakAction) -> ValidationDecision:
        if action.target_agent_id is None:
            return accept()
        target_id = action.target_agent_id
        if target_id not in self._states:
            return reject(
                FailureReason.ENVIRONMENT_REJECTION,
                detail="speak target unknown",
            )
        if target_id not in self._visible_agent_ids(action.agent_id):
            return reject(
                FailureReason.ENVIRONMENT_REJECTION,
                detail="speak target not adjacent",
            )
        return accept()

    def _visible_agent_ids(self, agent_id: str) -> list[str]:
        origin_node = self._states[agent_id].position[0]
        visible = [
            other_id
            for other_id, other_state in self._states.items()
            if other_id != agent_id
            and self._nodes_adjacent(origin_node, other_state.position[0])
        ]
        return sorted(visible)

    def _speak_audience(self, action: SpeakAction) -> list[str]:
        if action.target_agent_id is not None:
            return [action.target_agent_id]
        return self._visible_agent_ids(action.agent_id)

    def _event_visible_to(
        self,
        event: WorldEvent,
        agent_id: str,
        visible_set: set[str],
    ) -> bool:
        if isinstance(event, TickNotificationEvent):
            return True
        if isinstance(event, AgentArrivalEvent):
            return event.agent_id == agent_id or event.agent_id in visible_set
        if isinstance(event, SocialEvent):
            if event.speaker_id == agent_id:
                return True
            if event.audience_agent_ids:
                return agent_id in event.audience_agent_ids
            return event.speaker_id in visible_set
        return True
