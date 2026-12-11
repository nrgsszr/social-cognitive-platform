"""Phase-3 facade: prepare context, maintain cognition, select and invoke an architecture."""

from __future__ import annotations

import time
from dataclasses import dataclass

from core.cognitive_config import AgentCognitiveInitialConfig
from core.cognitive_schemas import Belief, ExecutedDecision, MemoryItem
from core.social_config import SocialV2Config
from core.social_schemas import (
    CognitiveTrace,
    NoOpAction,
    SocialAction,
    SocialActionResult,
    SocialPerception,
)
from modules.cognition.architecture import build_architectures
from modules.cognition.context import DecisionContext
from modules.cognition.contracts import DecisionComponents
from modules.cognition.goals import GoalProgressTracker, SocialGoalGenerator
from modules.cognition.selector import ArchitectureSelector
from modules.cognition.state import BeliefBuilder, CognitiveStateStore
from modules.memory.screening import MemoryScreener
from modules.perception.attention import ObservationAttention


@dataclass(frozen=True)
class PendingDecision:
    action: SocialAction
    trace: CognitiveTrace
    context: DecisionContext


class CognitivePolicy:
    def __init__(self, config: SocialV2Config, components: DecisionComponents):
        self.config = config
        self.components = components
        self.states = CognitiveStateStore()
        for aid in config.population.resolved_ids():
            self.states.initialize(
                aid,
                config.topic,
                config.population.profiles.get(aid, {}),
                config.cognitive_initial_states.get(aid, AgentCognitiveInitialConfig()),
            )
        self.attention = ObservationAttention(config.cognitive_processing.attention_limit)
        self.screening = MemoryScreener(config.cognitive_processing.memory_limit)
        self.beliefs = BeliefBuilder(config.cognitive_processing.belief_capacity)
        self.goals = SocialGoalGenerator(config.cognitive_goals)
        self.progress = GoalProgressTracker(config.cognitive_goals)
        self.selector = ArchitectureSelector(config.cognitive_architecture)
        self.architectures = build_architectures(
            config.cognitive_processing, config.cognitive_architecture
        )
        self._pending: dict[str, PendingDecision] = {}

    def propose(
        self,
        agent_id: str,
        perception: SocialPerception,
        memories: list[MemoryItem] | list[str],
        tick: int,
        candidates: tuple[str, ...] | None = None,
    ) -> tuple[SocialAction, CognitiveTrace]:
        if perception.agent_id != agent_id or perception.tick != tick:
            raise ValueError("propose actor/tick differs from its perception")
        if agent_id in self._pending:
            pending = self._pending[agent_id]
            if pending.trace.tick == tick:
                return pending.action.model_copy(deep=True), pending.trace.model_copy(deep=True)
            raise RuntimeError("previous proposal must be reconciled before another decision")
        state = self.states.get(agent_id)
        if tick <= state.last_updated_tick:
            raise ValueError("ticks must increase; executed decisions cannot be proposed twice")
        start = time.perf_counter()
        records = [
            m
            if isinstance(m, MemoryItem)
            else MemoryItem(
                memory_id=f"{agent_id}:legacy:{i}",
                agent_id=agent_id,
                tick=max(0, tick - 1),
                text=m,
                kind="legacy",
            )
            for i, m in enumerate(memories)
        ]
        attended, attention_scores = self.attention.select(perception, state)
        screened = self.screening.select(agent_id, records, state, attended, tick)
        state = self.beliefs.update(state, attended, screened, tick)
        enabled = tuple(
            a
            for a in (
                "create_post",
                "reply",
                "like_post",
                "repost",
                "quote_post",
                "follow",
                "unfollow",
                "no_op",
            )
            if self.config.social_actions.enabled(a)
            and a not in state.forbidden_actions
            and (candidates is None or a in candidates)
        )
        if "no_op" not in enabled:
            raise ValueError("the decision contract must allow no_op fallback")
        context = DecisionContext(
            agent_id=agent_id,
            tick=tick,
            topic=state.topic,
            perception=perception,
            attended=attended,
            memories=screened,
            state=state,
            allowed_actions=enabled,
        )
        generated = state.current_goal is None or state.current_goal.status != "active"
        if generated:
            initial = self.config.cognitive_initial_states.get(
                agent_id, AgentCognitiveInitialConfig()
            )
            goal = self.goals.generate(context, initial.max_goal_steps)
            state = state.model_copy(
                update={"current_goal": goal, "goal_counter": state.goal_counter + 1}
            )
            context = context.model_copy(update={"state": state})
        selection = self.selector.select(context)
        output = self.architectures[selection.architecture].run(context, self.components)
        action = output.action
        # Hard contract issues are guarded identically for every architecture.
        issues = [
            issue
            for issue in self.components.review_action(context, action)
            if issue != "goal_step_mismatch"
        ]
        if action.agent_id != agent_id:
            issues.append("actor_mismatch")
        if action.action_type not in context.allowed_actions:
            issues.append("action_forbidden")
        target = getattr(action, "target_post_id", None)
        if target is not None:
            if target not in {p.post_id for p in context.attended}:
                issues.append("target_outside_attention")
            if context.was_executed(action.action_type, target):
                issues.append("repeated_interaction")
        issues = sorted(set(issues))
        if issues:
            action = NoOpAction(agent_id=agent_id)
        state = state.model_copy(
            update={
                "architecture": selection.architecture,
                "architecture_dwell": state.architecture_dwell + 1
                if state.architecture == selection.architecture
                else 1,
            }
        )
        self.states.put(state)
        goal = state.current_goal
        trace = CognitiveTrace(
            agent_id=agent_id,
            tick=tick,
            architecture=selection.architecture,
            previous_architecture=selection.previous,
            architecture_switched=selection.switched,
            selection_reason=selection.reason,
            selection_signals=selection.signals,
            available_feed_item_ids=[p.post_id for p in perception.feed_items],
            attended_item_ids=[p.post_id for p in attended],
            attention_scores=attention_scores,
            retrieved_memory_ids=[m.memory_id for m in records],
            selected_memory_ids=[m.memory_id for m in screened],
            belief_count=len(state.beliefs),
            uncertainty=state.uncertainty,
            goal_id=goal.goal_id,
            goal_kind=goal.kind,
            goal_status=goal.status,
            goal_attempts=goal.attempts,
            goal_max_steps=goal.max_steps,
            goal_progress=goal.progress,
            goal_generated=generated,
            goal_step_action_types=list(context.required_actions),
            valuation_scores=output.scores,
            selected_option_id="guard_no_op" if issues else output.selected_option_id,
            decision_category=action.action_type,
            proposed_action_type=action.action_type,
            target_post_id=getattr(action, "target_post_id", None),
            stages=[
                "attention",
                "memory_screening",
                "update_beliefs",
                "maintain_goal",
                "select_architecture",
                *output.stages,
            ],
            branch_choices=output.branch_choices,
            branch_conflict=output.branch_conflict,
            feedback_passes=output.feedback_passes,
            review_issues=list(output.review_issues),
            coordination_issues=issues,
            component_calls=output.component_calls + 1,
            latency_ms=(time.perf_counter() - start) * 1000,
        )
        self._pending[agent_id] = PendingDecision(action.model_copy(deep=True), trace, context)
        return action, trace

    def pending_context(self, agent_id: str) -> DecisionContext:
        """Export an immutable-input probe before execution for later blinded annotation."""
        return self._pending[agent_id].context.model_copy(deep=True)

    def observe_result(self, result: SocialActionResult) -> CognitiveTrace:
        aid = result.action.agent_id
        pending = self._pending.get(aid)
        if pending is None or result.tick != pending.trace.tick or result.action != pending.action:
            raise ValueError("execution result does not match a pending proposal")
        state = self.states.get(aid)
        state, advanced = self.progress.reconcile(state, result)
        goal = state.current_goal
        record = ExecutedDecision(
            tick=result.tick,
            action_type=result.action.action_type,
            target_post_id=getattr(result.action, "target_post_id", None),
            target_agent_id=getattr(result.action, "target_agent_id", None),
            success=result.success,
            event_ids=tuple(e.event_id for e in result.events),
        )
        outcome = Belief(
            belief_id=f"execution:{result.tick}",
            text=f"{result.action.action_type}: success={result.success}",
            source="execution",
            source_id=f"result:{aid}:{result.tick}",
            confidence=1.0,
            updated_tick=result.tick,
        )
        state = state.model_copy(
            update={
                "action_history": (*state.action_history, record),
                "decision_count": state.decision_count + 1,
                "consecutive_failures": 0 if result.success else state.consecutive_failures + 1,
                "beliefs": (*state.beliefs, outcome)[
                    -self.config.cognitive_processing.belief_capacity :
                ],
            }
        )
        self.states.put(state)
        del self._pending[aid]
        return pending.trace.model_copy(
            update={
                "executed_success": result.success,
                "execution_event_ids": list(record.event_ids),
                "validation_reason": result.validation.reason,
                "goal_advanced": advanced,
                "goal_status": goal.status,
                "goal_attempts": goal.attempts,
                "goal_progress": goal.progress,
                "goal_completed": goal.status == "completed",
                "goal_expired": goal.status == "expired",
            }
        )
