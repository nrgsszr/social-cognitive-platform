from core.cognitive_schemas import ActionOption, ArchitectureResult
from core.social_schemas import NoOpAction
from modules.cognition.architecture.base import ArchitectureBase


class HierarchicalArchitecture(ArchitectureBase):
    """Goal/plan controller constrains a lower-level action selector."""

    def run(self, context, components) -> ArchitectureResult:
        options = self.options(context, components)
        constrained = tuple(o for o in options if o.action.action_type in context.required_actions)
        if not constrained:
            constrained = (
                ActionOption(option_id="no_op", action=NoOpAction(agent_id=context.agent_id)),
            )
        branches = {d: self.score(context, components, constrained, d) for d in self.weights}
        scores = self.merge(branches)
        selected = self.select(components, constrained, scores)
        return ArchitectureResult(
            action=selected.action,
            selected_option_id=selected.option_id,
            scores=scores,
            stages=(
                "goal_controller",
                "current_plan_step",
                "generate_options",
                "constrain_options",
                "value",
                "select",
            ),
            component_calls=5,
        )
