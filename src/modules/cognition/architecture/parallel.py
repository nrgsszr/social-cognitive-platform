from concurrent.futures import ThreadPoolExecutor

from core.cognitive_schemas import ArchitectureResult
from modules.cognition.architecture.base import ArchitectureBase


class ParallelArchitecture(ArchitectureBase):
    """Three concurrent read-only evaluators; deterministic weighted conflict resolution."""

    def run(self, context, components) -> ArchitectureResult:
        options = self.options(context, components)
        with ThreadPoolExecutor(max_workers=3, thread_name_prefix="cognitive-score") as executor:
            futures = {
                d: executor.submit(
                    self.score, context.model_copy(deep=True), components, options, d
                )
                for d in self.weights
            }
            branches = {d: f.result() for d, f in futures.items()}
        choices = {
            d: min(values, key=lambda key: (-values[key], key)) for d, values in branches.items()
        }
        scores = self.merge(branches)
        selected = self.select(components, options, scores)
        return ArchitectureResult(
            action=selected.action,
            selected_option_id=selected.option_id,
            scores=scores,
            stages=("generate_options", "parallel_scores", "resolve_by_weighted_merge", "select"),
            branch_choices=choices,
            branch_conflict=len(set(choices.values())) > 1,
            component_calls=5,
        )
