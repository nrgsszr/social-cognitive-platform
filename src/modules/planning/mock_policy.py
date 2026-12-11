"""Phase-1 reference ``PolicyEngine`` implementations (Student 2).

``MockLLMPolicy`` is deterministic via the ledger ``mock_llm_rng`` stream
(bound inside the injected gateway / MockLLM provider). It calls the LLM
only through the gateway abstraction.

``Level0BaselinePolicy`` never imports or accepts a gateway. It builds a
fixed-size candidate set from the closed action taxonomy, validates locally,
scores, and selects one proposal deterministically.
"""

from __future__ import annotations

import asyncio
import concurrent.futures
from dataclasses import dataclass
from typing import Protocol, runtime_checkable

from core.schemas import (
    ActionProposal,
    ActionType,
    LLMRequest,
    LLMResponse,
    MemoryContext,
    MoveAction,
    Perception,
    Position,
    SpeakAction,
    WaitAction,
)

# Frozen Level-0 candidate-set size (CONTRACTS.md §21.2).
LEVEL0_CANDIDATE_SET_SIZE: int = 3
_CLOSED_ACTION_TYPES: frozenset[ActionType] = frozenset({"move", "speak", "wait"})


@runtime_checkable
class LLMGatewayPort(Protocol):
    """Narrow async gateway surface used by ``MockLLMPolicy``."""

    async def complete(self, request: LLMRequest) -> LLMResponse: ...


def _run_async(coro: object) -> LLMResponse:
    """Run an async gateway call from sync ``propose``.

    Engine scheduling runs ``propose`` in a worker thread, so ``asyncio.run``
    is safe there. When a loop is already running (e.g. some async tests),
    execute ``asyncio.run`` on a dedicated thread.
    """

    async def _await_response() -> LLMResponse:
        result = await coro  # type: ignore[misc]
        if not isinstance(result, LLMResponse):
            raise TypeError("gateway.complete must return LLMResponse")
        return result

    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(_await_response())

    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(asyncio.run, _await_response()).result()


class MockLLMPolicy:
    """Deterministic LLM-mediated policy; gateway is the only LLM path."""

    def __init__(
        self,
        gateway: LLMGatewayPort,
        *,
        run_id: str,
        model_id: str = "mock-llm-v1",
        prompt_version: str = "v1",
    ) -> None:
        if not run_id:
            raise ValueError("run_id must be non-empty")
        self._gateway = gateway
        self._run_id = run_id
        self._model_id = model_id
        self._prompt_version = prompt_version

    def propose(
        self,
        agent_id: str,
        perception: Perception,
        memory: MemoryContext,
        tick: int,
    ) -> ActionProposal:
        prompt = self._build_prompt(agent_id, perception, memory, tick)
        request = LLMRequest(
            model_id=self._model_id,
            prompt=prompt,
            prompt_version=self._prompt_version,
            run_id=self._run_id,
            tick=tick,
            agent_id=agent_id,
        )
        response = _run_async(self._gateway.complete(request))
        return self._parse_action(response.text, agent_id, perception)

    @staticmethod
    def _build_prompt(
        agent_id: str,
        perception: Perception,
        memory: MemoryContext,
        tick: int,
    ) -> str:
        visible = ",".join(perception.visible_agent_ids)
        n_mem = len(memory.retrieved_records)
        return (
            f"agent={agent_id} tick={tick} "
            f"pos={perception.position[0]},{perception.position[1]} "
            f"visible=[{visible}] memory_n={n_mem} "
            f"Choose one ACTION: wait | move | speak"
        )

    @staticmethod
    def _parse_action(
        text: str,
        agent_id: str,
        perception: Perception,
    ) -> ActionProposal:
        lowered = text.lower()
        if "action: speak" in lowered:
            return SpeakAction(
                agent_id=agent_id,
                content="hello",
                target_agent_id=None,
            )
        if "action: move" in lowered:
            x, y = perception.position
            return MoveAction(
                agent_id=agent_id,
                target_position=(x + 1, y),
            )
        return WaitAction(agent_id=agent_id)


@dataclass(frozen=True)
class _ScoredCandidate:
    proposal: ActionProposal
    taxonomically_valid: bool
    score: float


class Level0BaselinePolicy:
    """LLM-free baseline: fixed 3-candidate set, local validate/score/select.

    Never uses an LLM path. Never calls the environment adapter.
    """

    def propose(
        self,
        agent_id: str,
        perception: Perception,
        memory: MemoryContext,
        tick: int,
    ) -> ActionProposal:
        del memory, tick
        if perception.agent_id != agent_id:
            raise ValueError("perception.agent_id must match propose agent_id")
        candidates = self._generate_candidates(agent_id, perception)
        if len(candidates) != LEVEL0_CANDIDATE_SET_SIZE:
            raise RuntimeError("Level-0 candidate set size invariant violated")
        scored = [self._validate_and_score(c) for c in candidates]
        return self._select(scored)

    def _generate_candidates(
        self,
        agent_id: str,
        perception: Perception,
    ) -> list[ActionProposal]:
        wait = WaitAction(agent_id=agent_id)
        speak = SpeakAction(
            agent_id=agent_id,
            content="hello",
            target_agent_id=None,
        )
        move = MoveAction(
            agent_id=agent_id,
            target_position=self._move_target(perception),
        )
        return [wait, speak, move]

    @staticmethod
    def _move_target(perception: Perception) -> Position:
        """CONTRACTS.md §21.2 frozen Level-0 move candidate."""
        x, y = perception.position
        if not perception.visible_agent_ids:
            # Grid: (x+1, y). Graph encoding uses y==0 so this is (x+1, 0).
            return (x + 1, y)

        first = perception.visible_agent_ids[0]
        # Graph hint: numeric agent ids map onto node positions (node_id, 0).
        if first.isdigit():
            return (int(first), 0)

        # Grid: one 4-connected step east as deterministic "toward" stand-in
        # when neighbor coordinates are not present on Perception.
        return (x + 1, y)

    @staticmethod
    def _validate_and_score(proposal: ActionProposal) -> _ScoredCandidate:
        """Local taxonomy check only — not adapter validation."""
        valid = proposal.action_type in _CLOSED_ACTION_TYPES
        if isinstance(proposal, WaitAction):
            score = 3.0 if valid else -1.0
        elif isinstance(proposal, SpeakAction):
            score = 2.0 if valid else -1.0
        elif isinstance(proposal, MoveAction):
            score = 1.0 if valid else -1.0
        else:  # pragma: no cover — closed union
            valid = False
            score = -1.0
        return _ScoredCandidate(
            proposal=proposal,
            taxonomically_valid=valid,
            score=score,
        )

    @staticmethod
    def _select(scored: list[_ScoredCandidate]) -> ActionProposal:
        """Prefer wait > speak > move among taxonomically valid candidates."""
        valid = [item for item in scored if item.taxonomically_valid]
        if not valid:
            # Closed taxonomy always yields at least WaitAction; defensive.
            return WaitAction(agent_id=scored[0].proposal.agent_id)
        # Highest score wins; ties broken by generation order (already wait>speak>move).
        best = max(valid, key=lambda item: item.score)
        return best.proposal
