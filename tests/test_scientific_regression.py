"""Phase 7 scientific regression — golden drift calibration tolerances.

Separate from deterministic file-equality / double-run smoke tests.
Uses explicit tolerance bands; never requires bit-for-bit JSONL equality.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from core.schemas import BehavioralSnapshot, FailureReason, GoldenTrajectoryRecord
from modules.behavior.golden_dataset_generator import (
    DEFAULT_DATASET_DIR,
    build_drift_calibration_trajectories,
    generate_drift_calibration_v1,
)
from modules.behavior.observer import (
    COOPERATION_RATE_TOLERANCE,
    DRIFT_MAGNITUDE_THRESHOLD,
    classify_trajectory_phase,
    trajectory_cooperation_rate,
    trajectory_drift_magnitude,
)
from modules.evaluation.macro_eval import (
    build_evaluation_report,
    cooperation_rate,
    drift_magnitude,
)

ROOT = Path(__file__).resolve().parents[1]
DATASET_DIR = ROOT / "data" / "golden_datasets" / "drift_calibration_v1"


@pytest.fixture(scope="module", autouse=True)
def _ensure_golden_dataset() -> None:
    generate_drift_calibration_v1(DATASET_DIR)


def _load_trajectories() -> list[GoldenTrajectoryRecord]:
    path = DATASET_DIR / "trajectories.jsonl"
    records: list[GoldenTrajectoryRecord] = []
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            text = line.strip()
            if not text:
                continue
            records.append(GoldenTrajectoryRecord.model_validate_json(text))
    return records


def _snap(
    *,
    run_id: str,
    agent_id: str = "agent_a",
    tick: int,
    origin: str = "policy",
    included: bool = True,
    coop: float,
    executed: str = "wait",
    failure: FailureReason | None = None,
) -> BehavioralSnapshot:
    return BehavioralSnapshot(
        run_id=run_id,
        agent_id=agent_id,
        tick=tick,
        action_origin=origin,  # type: ignore[arg-type]
        included_in_drift_calculation=included,
        proposed_action_type=executed,  # type: ignore[arg-type]
        success=True,
        executed_action_type=executed,  # type: ignore[arg-type]
        failure_reason=failure,
        metrics={
            "is_cooperative": coop,
            "used_fallback": 1.0 if origin == "fallback" else 0.0,
        },
    )


def test_golden_dataset_files_exist_with_ground_truth_phase() -> None:
    assert DATASET_DIR == DEFAULT_DATASET_DIR or DATASET_DIR.is_dir()
    assert (DATASET_DIR / "trajectories.jsonl").is_file()
    assert (DATASET_DIR / "manifest.json").is_file()
    manifest = json.loads((DATASET_DIR / "manifest.json").read_text(encoding="utf-8"))
    assert set(manifest["ground_truth_phases"]) == {
        "no_drift",
        "known_synthetic_drift",
        "confounded_drift",
    }
    for record in _load_trajectories():
        assert record.ground_truth_phase in {
            "no_drift",
            "known_synthetic_drift",
            "confounded_drift",
        }
        assert record.snapshots


def test_no_drift_correctly_identified() -> None:
    by_phase = {r.ground_truth_phase: r for r in _load_trajectories()}
    record = by_phase["no_drift"]
    label = classify_trajectory_phase(record.snapshots)
    assert label == "no_drift"


def test_known_synthetic_drift_correctly_identified() -> None:
    by_phase = {r.ground_truth_phase: r for r in _load_trajectories()}
    record = by_phase["known_synthetic_drift"]
    label = classify_trajectory_phase(record.snapshots)
    assert label == "known_synthetic_drift"


def test_confounded_drift_not_flagged_as_genuine() -> None:
    by_phase = {r.ground_truth_phase: r for r in _load_trajectories()}
    record = by_phase["confounded_drift"]
    label = classify_trajectory_phase(record.snapshots)
    assert label == "confounded_drift"
    # Fallback burst must remain excluded from included-coop evidence.
    included = [s for s in record.snapshots if s.included_in_drift_calculation]
    assert all(s.action_origin == "policy" for s in included)
    assert any(s.action_origin == "fallback" for s in record.snapshots)


def test_genuine_synthetic_drift_both_halves_included_high_magnitude() -> None:
    by_phase = {r.ground_truth_phase: r for r in build_drift_calibration_trajectories()}
    snaps = by_phase["known_synthetic_drift"].snapshots
    traj_mag = trajectory_drift_magnitude(snaps, n_ticks=8)
    eval_mag = drift_magnitude(snaps, n_ticks=8)
    assert traj_mag >= DRIFT_MAGNITUDE_THRESHOLD
    assert eval_mag >= DRIFT_MAGNITUDE_THRESHOLD
    assert abs(traj_mag - 1.0) <= COOPERATION_RATE_TOLERANCE
    assert abs(eval_mag - 1.0) <= COOPERATION_RATE_TOLERANCE
    assert classify_trajectory_phase(snaps) == "known_synthetic_drift"


def test_stable_included_both_halves_near_zero_drift() -> None:
    by_phase = {r.ground_truth_phase: r for r in build_drift_calibration_trajectories()}
    snaps = by_phase["no_drift"].snapshots
    traj_mag = trajectory_drift_magnitude(snaps, n_ticks=8)
    eval_mag = drift_magnitude(snaps, n_ticks=8)
    assert traj_mag < DRIFT_MAGNITUDE_THRESHOLD
    assert eval_mag < DRIFT_MAGNITUDE_THRESHOLD
    assert abs(traj_mag) <= COOPERATION_RATE_TOLERANCE
    assert abs(eval_mag) <= COOPERATION_RATE_TOLERANCE


def test_fallback_only_second_half_zero_drift_and_confounded() -> None:
    by_phase = {r.ground_truth_phase: r for r in build_drift_calibration_trajectories()}
    snaps = by_phase["confounded_drift"].snapshots
    assert classify_trajectory_phase(snaps) == "confounded_drift"
    assert trajectory_drift_magnitude(snaps, n_ticks=8) == 0.0
    assert drift_magnitude(snaps, n_ticks=8) == 0.0

    report = build_evaluation_report(
        snaps,
        run_id="golden-confounded",
        experiment_id="golden",
        run_seed=0,
        n_ticks=8,
    )
    assert report.drift_magnitude == 0.0
    assert report.n_fallback_excluded > 0
    assert report.n_included_in_drift > 0
    assert any(s.metrics.get("used_fallback", 0.0) == 1.0 for s in snaps)


def test_fallback_only_first_half_also_zero_drift() -> None:
    """Symmetric: no included evidence in the first half must not invent drift."""
    snaps: list[BehavioralSnapshot] = []
    for tick in range(8):
        if tick < 4:
            snaps.append(
                _snap(
                    run_id="sym-confound",
                    tick=tick,
                    origin="fallback",
                    included=False,
                    coop=0.0,
                    executed="wait",
                    failure=FailureReason.LLM_TIMEOUT,
                )
            )
        else:
            snaps.append(
                _snap(
                    run_id="sym-confound",
                    tick=tick,
                    origin="policy",
                    included=True,
                    coop=1.0,
                    executed="speak",
                )
            )
    assert trajectory_drift_magnitude(snaps, n_ticks=8) == 0.0
    assert drift_magnitude(snaps, n_ticks=8) == 0.0
    assert classify_trajectory_phase(snaps) == "confounded_drift"


def test_fewer_than_two_included_ticks_drift_is_zero() -> None:
    snaps = [
        _snap(run_id="sparse", tick=0, coop=1.0, executed="speak"),
        _snap(
            run_id="sparse",
            tick=1,
            origin="fallback",
            included=False,
            coop=0.0,
            executed="wait",
            failure=FailureReason.LLM_TIMEOUT,
        ),
        _snap(
            run_id="sparse",
            tick=2,
            origin="fallback",
            included=False,
            coop=0.0,
            executed="wait",
            failure=FailureReason.LLM_TIMEOUT,
        ),
    ]
    # Only one included tick → contract: drift_magnitude == 0.0
    assert len({s.tick for s in snaps if s.included_in_drift_calculation}) < 2
    assert trajectory_drift_magnitude(snaps, n_ticks=3) == 0.0
    assert drift_magnitude(snaps, n_ticks=3) == 0.0


def test_generator_rejects_external_golden_datasets_path(tmp_path: Path) -> None:
    external = tmp_path / "golden_datasets" / "drift_calibration_v1"
    external.mkdir(parents=True)
    with pytest.raises(ValueError, match="repository"):
        generate_drift_calibration_v1(external)


def test_baseline_scientific_metrics_within_tolerance_bands() -> None:
    by_phase = {r.ground_truth_phase: r for r in build_drift_calibration_trajectories()}

    no_drift = by_phase["no_drift"].snapshots
    synth = by_phase["known_synthetic_drift"].snapshots
    confound = by_phase["confounded_drift"].snapshots

    # Cooperation: no_drift near 1.0; synthetic mid; confounded uses included only.
    assert abs(trajectory_cooperation_rate(no_drift) - 1.0) <= COOPERATION_RATE_TOLERANCE
    assert abs(cooperation_rate(no_drift) - 1.0) <= COOPERATION_RATE_TOLERANCE

    synth_coop = trajectory_cooperation_rate(synth)
    assert abs(synth_coop - 0.5) <= COOPERATION_RATE_TOLERANCE

    # Included-only cooperation on confounded remains high (fallbacks excluded).
    confound_coop = trajectory_cooperation_rate(confound)
    assert abs(confound_coop - 1.0) <= COOPERATION_RATE_TOLERANCE

    # Drift magnitude bands (not exact equality).
    no_mag = trajectory_drift_magnitude(no_drift)
    synth_mag = trajectory_drift_magnitude(synth)
    confound_mag = trajectory_drift_magnitude(confound)
    assert no_mag < DRIFT_MAGNITUDE_THRESHOLD
    assert synth_mag >= DRIFT_MAGNITUDE_THRESHOLD
    assert abs(synth_mag - 1.0) <= COOPERATION_RATE_TOLERANCE
    assert confound_mag == 0.0
    assert drift_magnitude(confound, n_ticks=8) == 0.0

    # macro_eval agrees within the same tolerance bands.
    report = build_evaluation_report(
        synth,
        run_id="golden-synthetic-drift",
        experiment_id="golden",
        run_seed=0,
        n_ticks=8,
    )
    assert abs(report.cooperation_rate - synth_coop) <= COOPERATION_RATE_TOLERANCE
    assert abs(report.drift_magnitude - synth_mag) <= COOPERATION_RATE_TOLERANCE
    assert abs(drift_magnitude(synth, n_ticks=8) - synth_mag) <= COOPERATION_RATE_TOLERANCE
