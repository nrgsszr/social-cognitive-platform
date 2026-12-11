"""Protocol interfaces for injected cognition / topology / metrics.

Engine type hints bind to these protocols only (plus ``EnvironmentAdapter``).

``EnvironmentAdapter`` is **not** defined here. Per frozen architecture
(ARCHITECTURE.md §5.3, CONTRACTS.md §20.2, IMPLEMENTATION_PLAN Phase 2) the
port is owned by the environment package:

    ``environments.base.EnvironmentAdapter``

That is the single authoritative definition. This module must not re-define it
and must not import ``environments`` (dependency direction: environments → core).

``PolicyEngine.propose_batch`` is a documented future extension and is **not**
implemented on this protocol in MVP / Phase 2.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from core.schemas import (
    ActionProposal,
    ActionResult,
    AdjacencyList,
    BehavioralSnapshot,
    ExperienceRecord,
    MemoryContext,
    Perception,
    PhaseName,
)


@runtime_checkable
class MemoryEngine(Protocol):
    """Subjective memory store. Must not access environment or gateway."""

    def retrieve(
        self,
        agent_id: str,
        perception: Perception,
        tick: int,
    ) -> MemoryContext: ...

    def store(self, record: ExperienceRecord) -> None: ...


@runtime_checkable
class PolicyEngine(Protocol):
    """Technical planning interface.

    Scientific planning modules implement this protocol. Implementations may use
    an injected LLM gateway; they must not access or mutate the environment.

    Future optional extension (not part of this Protocol):
    ``propose_batch(...) -> list[ActionProposal]``.
    """

    def propose(
        self,
        agent_id: str,
        perception: Perception,
        memory: MemoryContext,
        tick: int,
    ) -> ActionProposal: ...


@runtime_checkable
class BehaviorObserver(Protocol):
    """Read-only behavioral instrument. No I/O, gateway, or state mutation."""

    def observe(
        self,
        run_id: str,
        perception: Perception,
        proposed_action: ActionProposal,
        action_result: ActionResult,
    ) -> BehavioralSnapshot: ...


@runtime_checkable
class TopologyEngine(Protocol):
    """Undirected adjacency provider constructed at initialization."""

    def get_adjacency_list(self) -> AdjacencyList: ...


@runtime_checkable
class MetricsEmitter(Protocol):
    """Bounded float metrics sink (logger-backed in later phases)."""

    def emit(
        self,
        payload: dict[str, float],
        *,
        run_id: str,
        tick: int,
        phase: PhaseName,
        agent_id: str | None = None,
    ) -> None: ...
