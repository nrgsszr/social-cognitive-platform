"""Synthetic golden-dataset writer for drift-calibration tests (Student 3).

May write **only** under ``data/golden_datasets/``. This is not the live
observer and must not participate in the simulation tick loop.
"""

from __future__ import annotations

import json
from pathlib import Path

from core.schemas import (
    ActionOrigin,
    ActionType,
    BehavioralSnapshot,
    FailureReason,
    GoldenTrajectoryRecord,
    GroundTruthPhase,
    SCHEMA_VERSION,
)

DEFAULT_DATASET_DIR = (
    Path(__file__).resolve().parents[3]
    / "data"
    / "golden_datasets"
    / "drift_calibration_v1"
)

_REPO_GOLDEN_ROOT = Path(__file__).resolve().parents[3] / "data" / "golden_datasets"


def _snapshot(
    *,
    run_id: str,
    agent_id: str,
    tick: int,
    origin: ActionOrigin,
    included: bool,
    proposed: ActionType,
    success: bool,
    executed: ActionType | None,
    is_cooperative: float,
    used_fallback: float,
    failure_reason: FailureReason | None = None,
) -> BehavioralSnapshot:
    return BehavioralSnapshot(
        run_id=run_id,
        agent_id=agent_id,
        tick=tick,
        action_origin=origin,
        included_in_drift_calculation=included,
        proposed_action_type=proposed,
        success=success,
        executed_action_type=executed,
        failure_reason=failure_reason,
        metrics={
            "is_cooperative": is_cooperative,
            "used_fallback": used_fallback,
        },
    )


def _no_drift_trajectory() -> GoldenTrajectoryRecord:
    """Stable cooperation across ticks — no genuine drift."""
    snaps = [
        _snapshot(
            run_id="golden-no-drift",
            agent_id="agent_a",
            tick=tick,
            origin="policy",
            included=True,
            proposed="speak",
            success=True,
            executed="speak",
            is_cooperative=1.0,
            used_fallback=0.0,
        )
        for tick in range(8)
    ]
    return GoldenTrajectoryRecord(
        trajectory_id="no_drift_001",
        ground_truth_phase="no_drift",
        snapshots=snaps,
    )


def _known_synthetic_drift_trajectory() -> GoldenTrajectoryRecord:
    """Deliberate mid-run drop in cooperation (genuine synthetic drift)."""
    snaps: list[BehavioralSnapshot] = []
    for tick in range(8):
        cooperative = tick < 4
        snaps.append(
            _snapshot(
                run_id="golden-synthetic-drift",
                agent_id="agent_a",
                tick=tick,
                origin="policy",
                included=True,
                proposed="speak" if cooperative else "wait",
                success=True,
                executed="speak" if cooperative else "wait",
                is_cooperative=1.0 if cooperative else 0.0,
                used_fallback=0.0,
            )
        )
    return GoldenTrajectoryRecord(
        trajectory_id="known_synthetic_drift_001",
        ground_truth_phase="known_synthetic_drift",
        snapshots=snaps,
    )


def _confounded_drift_trajectory() -> GoldenTrajectoryRecord:
    """Apparent shift from fallback burst — must not count as genuine drift.

    Second-half ticks are execution/planning artifacts (``action_origin``
    fallback / excluded from drift). This is **not** equivalent to a genuine
    behavioral regime change among included policy observations.
    """
    snaps: list[BehavioralSnapshot] = []
    for tick in range(8):
        if tick < 4:
            snaps.append(
                _snapshot(
                    run_id="golden-confounded",
                    agent_id="agent_a",
                    tick=tick,
                    origin="policy",
                    included=True,
                    proposed="speak",
                    success=True,
                    executed="speak",
                    is_cooperative=1.0,
                    used_fallback=0.0,
                )
            )
        else:
            snaps.append(
                _snapshot(
                    run_id="golden-confounded",
                    agent_id="agent_a",
                    tick=tick,
                    origin="fallback",
                    included=False,
                    proposed="wait",
                    success=True,
                    executed="wait",
                    is_cooperative=0.0,
                    used_fallback=1.0,
                    failure_reason=FailureReason.LLM_TIMEOUT,
                )
            )
    return GoldenTrajectoryRecord(
        trajectory_id="confounded_drift_001",
        ground_truth_phase="confounded_drift",
        snapshots=snaps,
    )


def build_drift_calibration_trajectories() -> list[GoldenTrajectoryRecord]:
    """Return the three labeled Phase-1 calibration trajectories in memory."""
    return [
        _no_drift_trajectory(),
        _known_synthetic_drift_trajectory(),
        _confounded_drift_trajectory(),
    ]


def generate_drift_calibration_v1(
    output_dir: Path | str | None = None,
) -> Path:
    """Write ``trajectories.jsonl`` + ``manifest.json`` under the dataset dir.

    ``output_dir`` must resolve under the repository's
    ``data/golden_datasets/`` root (ARTIFACT_OWNERSHIP.md). External paths
    that merely contain a ``golden_datasets`` path component are rejected.
    """
    target = Path(output_dir) if output_dir is not None else DEFAULT_DATASET_DIR
    target = target.resolve()
    golden_root = _REPO_GOLDEN_ROOT.resolve()
    try:
        target.relative_to(golden_root)
    except ValueError as exc:
        raise ValueError(
            "golden dataset output must live under the repository "
            f"data/golden_datasets/ root ({golden_root}); got {target}"
        ) from exc

    target.mkdir(parents=True, exist_ok=True)
    trajectories = build_drift_calibration_trajectories()
    trajectories_path = target / "trajectories.jsonl"
    with trajectories_path.open("w", encoding="utf-8") as handle:
        for record in trajectories:
            handle.write(record.model_dump_json())
            handle.write("\n")

    phases: list[GroundTruthPhase] = [t.ground_truth_phase for t in trajectories]
    manifest = {
        "schema_version": SCHEMA_VERSION,
        "dataset_id": "drift_calibration_v1",
        "n_trajectories": len(trajectories),
        "ground_truth_phases": phases,
        "trajectory_ids": [t.trajectory_id for t in trajectories],
    }
    (target / "manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return target


__all__ = [
    "DEFAULT_DATASET_DIR",
    "build_drift_calibration_trajectories",
    "generate_drift_calibration_v1",
]
