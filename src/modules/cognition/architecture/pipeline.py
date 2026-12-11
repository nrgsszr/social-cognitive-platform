from core.cognitive_schemas import ArchitectureResult
from modules.cognition.architecture.base import ArchitectureBase


class PipelineArchitecture(ArchitectureBase):
    """Generate -> sequential valuation -> merge -> select."""

    def run(self, context, components) -> ArchitectureResult:
        options = self.options(context, components)
        branches = {d: self.score(context, components, options, d) for d in self.weights}
        scores = self.merge(branches)
        selected = self.select(components, options, scores)
        return ArchitectureResult(
            action=selected.action,
            selected_option_id=selected.option_id,
            scores=scores,
            stages=(
                "generate_options",
                "score_goal",
                "score_relevance",
                "score_social",
                "merge",
                "select",
            ),
            component_calls=5,
        )
