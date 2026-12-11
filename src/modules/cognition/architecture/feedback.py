from core.cognitive_schemas import ArchitectureResult
from core.social_schemas import NoOpAction
from modules.cognition.architecture.base import ArchitectureBase


class FeedbackArchitecture(ArchitectureBase):
    """Bounded propose -> review -> repair loop; no world action inside this loop."""

    def __init__(self, config, max_passes=2):
        super().__init__(config)
        self.max_passes = max_passes

    def run(self, context, components) -> ArchitectureResult:
        options = self.options(context, components)
        all_issues: list[str] = []
        calls = 1
        scores = {}
        for attempt in range(self.max_passes):
            branches = {d: self.score(context, components, options, d) for d in self.weights}
            scores = self.merge(branches)
            selected = self.select(components, options, scores)
            issues = components.review_action(context, selected.action)
            calls += 5
            all_issues.extend(issues)
            if not issues:
                return ArchitectureResult(
                    action=selected.action,
                    selected_option_id=selected.option_id,
                    scores=scores,
                    stages=("generate_options", "value", "select", "review", "repair_if_needed"),
                    feedback_passes=attempt + 1,
                    review_issues=tuple(all_issues),
                    component_calls=calls,
                )
            # Repair prioritizes the current goal's executable step, excluding the rejected option.
            repaired = []
            for option in options:
                if (
                    option.option_id != selected.option_id
                    and option.action.action_type in context.required_actions
                ):
                    calls += 1
                    if not components.review_action(context, option.action):
                        repaired.append(option)
            options = tuple(repaired)
            if not options:
                break
        return ArchitectureResult(
            action=NoOpAction(agent_id=context.agent_id),
            selected_option_id="no_op",
            scores=scores,
            stages=("generate_options", "value", "select", "review", "safe_fallback"),
            feedback_passes=attempt + 1,
            review_issues=tuple(all_issues),
            component_calls=calls,
        )
