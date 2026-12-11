"""Per-agent cognitive state ownership and attributed belief construction."""

from __future__ import annotations

from core.cognitive_config import AgentCognitiveInitialConfig
from core.cognitive_schemas import Belief, CognitiveState, MemoryItem
from core.social_schemas import FeedItem
from modules.perception.attention import words


def expressed_stance(text: str) -> float | None:
    """A conservative lexical toy model; it is NOT a semantic truth classifier."""
    terms = words(text)
    positive = bool(terms & {"support", "agree", "favor", "موافقم", "موافق", "حمایت"})
    negative = bool(terms & {"oppose", "disagree", "against", "مخالفم", "مخالف", "مخالفت"})
    if positive == negative:
        return None
    return 1.0 if positive else -1.0


class CognitiveStateStore:
    def __init__(self) -> None:
        self._states: dict[str, CognitiveState] = {}

    def initialize(
        self,
        agent_id: str,
        topic: str,
        profile: dict[str, str],
        initial: AgentCognitiveInitialConfig,
    ) -> None:
        if agent_id in self._states:
            raise ValueError("agent cognition has already been initialized")
        beliefs = tuple(
            Belief(
                belief_id=f"initial:{i}",
                text=b.text,
                source="scenario",
                source_id=f"scenario:{agent_id}:{i}",
                confidence=b.confidence,
                updated_tick=-1,
            )
            for i, b in enumerate(initial.beliefs)
        )
        self.put(
            CognitiveState(
                agent_id=agent_id,
                topic=topic,
                profile=dict(profile),
                interests=initial.interests,
                forbidden_actions=initial.forbidden_actions,
                stance=initial.stance,
                uncertainty=initial.uncertainty,
                beliefs=beliefs,
            )
        )

    def get(self, agent_id: str) -> CognitiveState:
        return self._states[agent_id].model_copy(deep=True)

    def put(self, state: CognitiveState) -> None:
        # Validate updates too: Pydantic model_copy(update=...) alone does not validate.
        self._states[state.agent_id] = CognitiveState.model_validate(state.model_dump())

    def snapshot(self) -> dict[str, dict]:
        return {aid: state.model_dump(mode="json") for aid, state in sorted(self._states.items())}


class BeliefBuilder:
    def __init__(self, capacity: int = 64) -> None:
        self.capacity = capacity

    def update(
        self,
        state: CognitiveState,
        attended: tuple[FeedItem, ...],
        memories: tuple[MemoryItem, ...],
        tick: int,
    ) -> CognitiveState:
        beliefs = {b.belief_id: b for b in state.beliefs}
        for memory in memories:
            if memory.kind == "observation" and memory.post_id:
                key = f"post:{memory.post_id}"
                if key not in beliefs:
                    beliefs[key] = Belief(
                        belief_id=key,
                        text=memory.text,
                        source="memory",
                        source_id=memory.post_id,
                        author_id=memory.author_id,
                        confidence=0.5,
                        updated_tick=tick,
                        stance=expressed_stance(memory.text),
                    )
        for post in attended:
            beliefs[f"post:{post.post_id}"] = Belief(
                belief_id=f"post:{post.post_id}",
                text=post.content,
                source="observation",
                source_id=post.post_id,
                author_id=post.author_id,
                confidence=0.5,
                updated_tick=tick,
                stance=expressed_stance(post.content),
            )
        kept = tuple(
            sorted(beliefs.values(), key=lambda b: (b.updated_tick, b.belief_id))[-self.capacity :]
        )
        stances = [b.stance for b in kept if b.stance is not None]
        mean = sum(stances) / len(stances) if stances else state.stance
        disagreement = max(stances) - min(stances) if stances else 0.0
        uncertainty = (
            min(1.0, 0.45 + 0.25 * disagreement)
            if stances
            else (max(0.2, state.uncertainty - 0.1) if attended else state.uncertainty)
        )
        return state.model_copy(
            update={
                "beliefs": kept,
                "stance": 0.8 * state.stance + 0.2 * mean,
                "uncertainty": uncertainty,
                "last_updated_tick": tick,
            }
        )
