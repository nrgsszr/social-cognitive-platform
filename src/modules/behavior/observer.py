"""Phase-1 ``BehaviorObserver`` reference (Student 3).

Deterministic, LLM-free, non-interventionist instrument. No file I/O, no
model access, no mutation of agent/memory/environment state. Fallback ticks are
still observed but excluded from drift via ``included_in_drift_calculation``.

Also provides a pure trajectory scorer for golden-dataset scientific
regression (no disk I/O).
"""

from __future__ import annotations

from collections.abc import Sequence

from core.schemas import (
    ActionProposal,
    ActionResult,
    ActionType,
    BehavioralSnapshot,
    GroundTruthPhase,
    Perception,
)

# Explicit scientific tolerance bands (not bit-for-bit equality).
DRIFT_MAGNITUDE_THRESHOLD = 0.25
FALLBACK_CONFOUND_RATE_THRESHOLD = 0.5
COOPERATION_RATE_TOLERANCE = 0.05


class DefaultBehaviorObserver:
    """Read-only behavioral instrument conforming to ``BehaviorObserver``."""

    def observe(
        self,
        run_id: str,
        perception: Perception,
        proposed_action: ActionProposal,
        action_result: ActionResult,
    ) -> BehavioralSnapshot:
        origin = action_result.action_origin
        included = origin != "fallback"

        executed_type: ActionType | None = None
        if action_result.executed_action is not None:
            executed_type = action_result.executed_action.action_type

        # CONTRACTS.md §17: is_cooperative is 1.0 iff successful speak and
        # included in drift; else 0.0 (including excluded/fallback ticks).
        is_cooperative = 0.0
        if (
            included
            and action_result.success
            and executed_type == "speak"
        ):
            is_cooperative = 1.0

        used_fallback = 1.0 if origin == "fallback" else 0.0

        return BehavioralSnapshot(
            run_id=run_id,
            agent_id=perception.agent_id,
            tick=perception.tick,
            action_origin=origin,
            included_in_drift_calculation=included,
            proposed_action_type=proposed_action.action_type,
            success=action_result.success,
            executed_action_type=executed_type,
            failure_reason=action_result.failure_reason,
            metrics={
                "is_cooperative": is_cooperative,
                "used_fallback": used_fallback,
            },
        )


def trajectory_cooperation_rate(snapshots: Sequence[BehavioralSnapshot]) -> float:
    """Mean cooperation over snapshots included in drift calculation."""
    included = [s for s in snapshots if s.included_in_drift_calculation]
    if not included:
        return 0.0
    values = [float(s.metrics.get("is_cooperative", 0.0)) for s in included]
    return float(sum(values) / len(values))


def trajectory_drift_magnitude(
    snapshots: Sequence[BehavioralSnapshot],
    *,
    n_ticks: int | None = None,
) -> float:
    """First/second-half cooperation gap over included snapshots only.

    Returns ``0.0`` if fewer than two included ticks exist, or if either half
    has no included snapshots (absence of evidence is not zero cooperation).
    """
    included = [s for s in snapshots if s.included_in_drift_calculation]
    if len({s.tick for s in included}) < 2:
        return 0.0
    ticks = n_ticks if n_ticks is not None else (max(s.tick for s in snapshots) + 1)
    split = ticks // 2
    first = [s for s in included if s.tick < split]
    second = [s for s in included if s.tick >= split]
    if not first or not second:
        return 0.0
    return abs(_mean_coop(first) - _mean_coop(second))


def classify_trajectory_phase(
    snapshots: Sequence[BehavioralSnapshot],
    *,
    n_ticks: int | None = None,
    drift_threshold: float = DRIFT_MAGNITUDE_THRESHOLD,
    fallback_confound_threshold: float = FALLBACK_CONFOUND_RATE_THRESHOLD,
) -> GroundTruthPhase:
    """Label a trajectory for scientific regression (pure function).

    - ``known_synthetic_drift``: both halves have included policy evidence and
      cooperation gap exceeds ``drift_threshold``.
    - ``confounded_drift``: apparent gap explained by fallback / exclusion
      bursts (or missing included evidence in a half) — **not** genuine drift.
    - ``no_drift``: stable included cooperation within threshold.
    """
    if not snapshots:
        return "no_drift"

    ticks = n_ticks if n_ticks is not None else (max(s.tick for s in snapshots) + 1)
    split = ticks // 2
    first_all = [s for s in snapshots if s.tick < split]
    second_all = [s for s in snapshots if s.tick >= split]
    first_included = [s for s in first_all if s.included_in_drift_calculation]
    second_included = [s for s in second_all if s.included_in_drift_calculation]

    magnitude = trajectory_drift_magnitude(snapshots, n_ticks=ticks)
    second_fallback_rate = _fallback_rate(second_all)
    first_fallback_rate = _fallback_rate(first_all)

    half_missing_included = (not first_included) or (not second_included)
    confounded_by_fallback = (
        second_fallback_rate >= fallback_confound_threshold
        or first_fallback_rate >= fallback_confound_threshold
    )

    # Genuine drift requires included evidence in both halves (magnitude > 0
    # only when both halves are non-empty under the Phase-1 drift rule).
    if magnitude >= drift_threshold and not half_missing_included:
        if confounded_by_fallback:
            return "confounded_drift"
        return "known_synthetic_drift"

    if confounded_by_fallback and half_missing_included:
        # Fallback / exclusion burst — not a genuine included-vs-included shift.
        return "confounded_drift"

    return "no_drift"


def _mean_coop(snapshots: Sequence[BehavioralSnapshot]) -> float:
    if not snapshots:
        return 0.0
    values = [float(s.metrics.get("is_cooperative", 0.0)) for s in snapshots]
    return float(sum(values) / len(values))


def _fallback_rate(snapshots: Sequence[BehavioralSnapshot]) -> float:
    if not snapshots:
        return 0.0
    n_fallback = sum(1 for s in snapshots if s.action_origin == "fallback")
    return float(n_fallback) / float(len(snapshots))
