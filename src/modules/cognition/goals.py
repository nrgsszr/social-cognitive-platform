"""Context-driven social goals with bounded, execution-grounded progress."""

from __future__ import annotations

from core.cognitive_config import GoalConfig
from core.cognitive_schemas import CognitiveState, Goal, GoalStep
from core.social_schemas import SocialActionResult
from modules.cognition.context import DecisionContext

EVENT_FOR_ACTION = {
    "create_post": "post_created",
    "reply": "reply_created",
    "like_post": "post_liked",
    "repost": "post_reposted",
    "quote_post": "quote_post_created",
    "follow": "follow_created",
    "unfollow": "follow_removed",
}


class SocialGoalGenerator:
    """A replaceable rule baseline, not an LLM or unrestricted goal invention."""

    def __init__(self, config: GoalConfig):
        self.config = config

    def generate(self, context: DecisionContext, max_steps: int | None = None) -> Goal:
        state = context.state
        budget = max_steps or self.config.max_steps_per_goal
        last = state.goal_history[-1].kind if state.goal_history else None
        allowed = set(context.allowed_actions)
        fresh = lambda kind: [
            p for p in context.attended if not context.was_executed(kind, p.post_id)
        ]
        # Repeated failures temporarily prioritize a feasible public contribution.
        if state.consecutive_failures and "create_post" in allowed:
            kind, actions, count = "start_discussion", ("create_post",), 1
        elif fresh("reply") and "reply" in allowed and last != "exchange_views":
            kind, actions = "exchange_views", ("reply",)
            count = min(self.config.interaction_steps, len(fresh("reply")), budget)
        elif (
            context.attended and {"quote_post", "repost"} & allowed and last != "share_information"
        ):
            actions = tuple(a for a in ("quote_post", "repost") if a in allowed and fresh(a))
            if actions:
                kind, count = "share_information", 1
            elif "create_post" in allowed:
                kind, actions, count = "start_discussion", ("create_post",), 1
            else:
                kind, actions, count = "wait", ("no_op",), 1
        elif fresh("like_post") and "like_post" in allowed:
            kind, actions = "acknowledge", ("like_post",)
            count = min(self.config.interaction_steps, len(fresh("like_post")), budget)
        elif "create_post" in allowed:
            kind, actions, count = "start_discussion", ("create_post",), 1
        elif fresh("reply") and "reply" in allowed:
            kind, actions, count = "exchange_views", ("reply",), 1
        else:
            kind, actions, count = "wait", ("no_op",), 1
        labels = {
            "start_discussion": "Publish my current view",
            "exchange_views": "Respond to distinct observed contributions",
            "share_information": "Share an observed contribution with my audience",
            "acknowledge": "Acknowledge distinct observed contributions",
            "wait": "Wait for an admissible social opportunity",
        }
        goal_id = f"{state.agent_id}:goal:{state.goal_counter + 1:04d}"
        budget = max_steps or self.config.step_budgets.get(kind, self.config.max_steps_per_goal)
        count = min(count, budget)
        return Goal(
            goal_id=goal_id,
            kind=kind,
            topic=context.topic,
            description=f"{labels[kind]} about {context.topic}",
            created_tick=context.tick,
            max_steps=budget,
            plan=tuple(
                GoalStep(
                    step_id=f"{goal_id}:step:{i + 1}",
                    description=labels[kind],
                    action_types=actions,
                )
                for i in range(count)
            ),
        )


class GoalProgressTracker:
    def __init__(self, config: GoalConfig):
        self.config = config

    def reconcile(
        self, state: CognitiveState, result: SocialActionResult
    ) -> tuple[CognitiveState, bool]:
        goal = state.current_goal
        if goal is None or goal.status != "active":
            raise ValueError("an executed cognitive decision must have an active goal")
        step = goal.current_step
        expected = EVENT_FOR_ACTION.get(result.action.action_type)
        used_evidence = {eid for h in state.action_history for eid in h.event_ids}
        target = getattr(result.action, "target_post_id", None)
        evidence = tuple(
            e.event_id
            for e in result.events
            if e.agent_id == state.agent_id
            and e.tick == result.tick
            and e.event_type == expected
            and e.event_id not in used_evidence
            and (target is None or getattr(e, "target_post_id", None) == target)
        )
        # A successful no-op, failed action, or duplicate target cannot establish progress.
        repeated = target is not None and any(
            h.success and h.action_type == result.action.action_type and h.target_post_id == target
            for h in state.action_history
        )
        advanced = bool(
            result.success
            and result.validation.accepted
            and evidence
            and not repeated
            and step
            and result.action.action_type in step.action_types
            and goal.kind != "wait"
        )
        plan = tuple(
            s.model_copy(update={"completed": True, "evidence_ids": evidence})
            if advanced and step is not None and s.step_id == step.step_id
            else s
            for s in goal.plan
        )
        attempts = goal.attempts + 1
        completed = all(s.completed for s in plan)
        expired = not completed and attempts >= goal.max_steps
        updated = Goal.model_validate(
            goal.model_dump()
            | {
                "plan": [s.model_dump() for s in plan],
                "attempts": attempts,
                "status": "completed" if completed else "expired" if expired else "active",
                "finished_tick": result.tick if completed or expired else None,
                "completion_reason": "executed_event_evidence"
                if completed
                else ("step_budget_exhausted" if expired else None),
            }
        )
        history = state.goal_history
        if updated.status != "active":
            history = (*history, updated)[-self.config.max_goal_history :]
        return state.model_copy(update={"current_goal": updated, "goal_history": history}), advanced
