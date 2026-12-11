"""EnvironmentAdapter protocol — sole authoritative port definition.

**Home (frozen):** ``src/environments/base.py``
(ARCHITECTURE.md §5.3; CONTRACTS.md §20.2; IMPLEMENTATION_PLAN Phase 2).

This module depends only on ``core.schemas`` (and stdlib). It does not import
concrete adapters. Cognition protocols live in ``core.protocols``; this port is
intentionally environment-owned so ``core`` never imports ``environments``.
"""

from __future__ import annotations

import random
from typing import Protocol, Sequence, runtime_checkable

from core.schemas import (
    ActionProposal,
    ActionResult,
    AgentState,
    PendingExecution,
    Perception,
    ValidationDecision,
    WorldDelta,
)


@runtime_checkable
class EnvironmentAdapter(Protocol):
    """World port owned by environment infrastructure, not cognition."""

    def initialize(
        self,
        agent_ids: Sequence[str],
        ledger_stream_environment: random.Random,
    ) -> dict[str, AgentState]: ...

    def collect_perceptions(self, tick: int) -> dict[str, Perception]: ...

    def validate_action(
        self,
        action: ActionProposal,
        state: AgentState,
    ) -> ValidationDecision: ...

    def execute_actions(
        self,
        ordered_actions: Sequence[PendingExecution],
        tick: int,
    ) -> dict[str, ActionResult]: ...

    def get_agent_states(self) -> dict[str, AgentState]: ...

    def step_world(self, tick: int) -> WorldDelta: ...

    def snapshot_state(self) -> dict[str, AgentState]: ...

    def restore_state(self, states: dict[str, AgentState]) -> None: ...
