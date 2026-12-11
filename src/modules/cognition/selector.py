"""Fixed selection and observable-rule runtime selection, independent per agent."""

from __future__ import annotations

from core.cognitive_config import CognitiveArchitectureConfig
from core.cognitive_schemas import ArchitectureSelection
from modules.cognition.context import DecisionContext


class ArchitectureSelector:
    def __init__(self, config: CognitiveArchitectureConfig):
        self.config = config

    def select(self, context: DecisionContext) -> ArchitectureSelection:
        state = context.state
        previous = state.architecture
        goal = state.current_goal
        remaining = sum(not s.completed for s in goal.plan) if goal else 0
        signals = {
            "feed_load": float(len(context.perception.feed_items)),
            "uncertainty": state.uncertainty,
            "consecutive_failures": float(state.consecutive_failures),
            "remaining_plan_steps": float(remaining),
            "architecture_dwell": float(state.architecture_dwell),
        }
        chosen, reason = self.config.type, "fixed_configuration"
        if self.config.mode == "dynamic":
            if state.consecutive_failures >= self.config.failure_threshold:
                desired, reason = "feedback", "execution_failures"
            elif len(context.perception.feed_items) >= self.config.feed_load_threshold:
                desired, reason = "parallel", "high_feed_load"
            elif state.uncertainty >= self.config.uncertainty_threshold:
                desired, reason = "feedback", "high_uncertainty"
            elif remaining > 1:
                desired, reason = "hierarchical", "multi_step_goal"
            else:
                desired, reason = "pipeline", "simple_decision"
            chosen = desired if desired in self.config.allowed else self.config.type
            if desired not in self.config.allowed:
                reason = "desired_architecture_unavailable"
            if (
                previous
                and chosen != previous
                and state.architecture_dwell < self.config.min_dwell_steps
            ):
                chosen, reason = previous, "minimum_dwell_guard"
        return ArchitectureSelection(
            architecture=chosen,
            previous=previous,
            switched=previous is not None and previous != chosen,
            reason=reason,
            signals=signals,
        )
