"""Common orchestration support, with checked Student-2 component boundaries."""

from __future__ import annotations

import math
from typing import Protocol

from core.cognitive_config import ProcessingConfig
from core.cognitive_schemas import ActionOption, ArchitectureResult
from core.social_schemas import NoOpAction
from modules.cognition.context import DecisionContext
from modules.cognition.contracts import DecisionComponents, ScoreDimension


class CognitiveArchitecture(Protocol):
    def run(
        self, context: DecisionContext, components: DecisionComponents
    ) -> ArchitectureResult: ...


class ArchitectureBase:
    def __init__(self, config: ProcessingConfig):
        total = config.goal_weight + config.relevance_weight + config.social_weight
        self.weights = {
            "goal": config.goal_weight / total,
            "relevance": config.relevance_weight / total,
            "social": config.social_weight / total,
        }

    def options(
        self, ctx: DecisionContext, backend: DecisionComponents
    ) -> tuple[ActionOption, ...]:
        options = backend.generate_options(ctx)
        if not options:
            options = (ActionOption(option_id="no_op", action=NoOpAction(agent_id=ctx.agent_id)),)
        if len({o.option_id for o in options}) != len(options):
            raise ValueError("decision component returned duplicate option IDs")
        if any(o.action.agent_id != ctx.agent_id for o in options):
            raise ValueError("decision component returned another agent's action")
        return options

    def score(
        self,
        ctx: DecisionContext,
        backend: DecisionComponents,
        options: tuple[ActionOption, ...],
        dimension: ScoreDimension,
    ) -> dict[str, float]:
        result = backend.score_options(ctx, options, dimension)
        if set(result) != {o.option_id for o in options}:
            raise ValueError("scorer must return exactly one value for every option ID")
        if any(not math.isfinite(v) or not 0 <= v <= 1 for v in result.values()):
            raise ValueError("option scores must be finite numbers in [0, 1]")
        return result

    def merge(self, branches: dict[str, dict[str, float]]) -> dict[str, float]:
        ids = next(iter(branches.values()))
        return {
            key: sum(self.weights[d] * values[key] for d, values in branches.items()) for key in ids
        }

    def select(self, backend, options, scores) -> ActionOption:
        selected = backend.select_option(options, scores)
        if selected not in options:
            raise ValueError("selector must return an unchanged member of its option set")
        return selected
