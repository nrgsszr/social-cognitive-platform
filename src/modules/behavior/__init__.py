"""Student 3 — behavioral observation and golden-dataset calibration."""

from modules.behavior.golden_dataset_generator import (
    DEFAULT_DATASET_DIR,
    build_drift_calibration_trajectories,
    generate_drift_calibration_v1,
)
from modules.behavior.observer import (
    COOPERATION_RATE_TOLERANCE,
    DRIFT_MAGNITUDE_THRESHOLD,
    DefaultBehaviorObserver,
    classify_trajectory_phase,
    trajectory_cooperation_rate,
    trajectory_drift_magnitude,
)

__all__ = [
    "COOPERATION_RATE_TOLERANCE",
    "DEFAULT_DATASET_DIR",
    "DRIFT_MAGNITUDE_THRESHOLD",
    "DefaultBehaviorObserver",
    "build_drift_calibration_trajectories",
    "classify_trajectory_phase",
    "generate_drift_calibration_v1",
    "trajectory_cooperation_rate",
    "trajectory_drift_magnitude",
]
