"""Student-2 plug-in contract: shared inputs/outputs across all architectures."""

from __future__ import annotations

from typing import Literal, Protocol

from core.cognitive_schemas import ActionOption
from core.social_schemas import SocialAction
from modules.cognition.context import DecisionContext

ScoreDimension = Literal["goal", "relevance", "social"]


class DecisionComponents(Protocol):
    """Implementations must be pure and safe for concurrent read-only scoring."""

    def generate_options(self, context: DecisionContext) -> tuple[ActionOption, ...]: ...

    def score_options(
        self, context: DecisionContext, options: tuple[ActionOption, ...], dimension: ScoreDimension
    ) -> dict[str, float]: ...

    def select_option(
        self, options: tuple[ActionOption, ...], scores: dict[str, float]
    ) -> ActionOption: ...

    def review_action(self, context: DecisionContext, action: SocialAction) -> tuple[str, ...]: ...
