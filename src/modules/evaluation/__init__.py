"""Student 4 evaluation research package."""

from modules.evaluation.macro_eval import (
    build_evaluation_report,
    compute_matched_seed_contrasts,
    cooperation_rate,
    drift_magnitude,
    load_behavior_snapshots,
    write_evaluation,
)

__all__ = [
    "build_evaluation_report",
    "compute_matched_seed_contrasts",
    "cooperation_rate",
    "drift_magnitude",
    "load_behavior_snapshots",
    "write_evaluation",
]
