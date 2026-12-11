"""Run-level evaluation (Student 4 research). Sole writer of ``evaluation.json``.

Experimental unit is the simulation **run/seed**. Agents appear only as
nested ``per_agent`` detail and must never be treated as independent
statistical replicates.

Not a tick-loop participant. Invoked after the final tick's ``emit_metrics``
by Phase 7 tests or the Phase 8 controller.
"""

from __future__ import annotations

import json
import math
import statistics
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from pydantic import TypeAdapter

from core.config import RunManifest
from core.schemas import BehavioralSnapshot, EvaluationReport, MatchedSeedContrast

_BEHAVIOR_ADAPTER: TypeAdapter[BehavioralSnapshot] = TypeAdapter(BehavioralSnapshot)

_CONTRAST_KEYS = (
    "paired_seed_count",
    "mean_control",
    "mean_treatment",
    "mean_contrast",
    "contrast_std",
    "missing_seeds",
)


def load_behavior_snapshots(run_dir: str | Path) -> list[BehavioralSnapshot]:
    """Read ``behavior.jsonl`` from a run (or replay) directory."""
    path = Path(run_dir) / "behavior.jsonl"
    if not path.is_file():
        return []
    snapshots: list[BehavioralSnapshot] = []
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            text = line.strip()
            if not text:
                continue
            snapshots.append(_BEHAVIOR_ADAPTER.validate_json(text))
    return snapshots


def cooperation_rate(snapshots: Sequence[BehavioralSnapshot]) -> float:
    """Mean ``is_cooperative`` over snapshots included in drift calculation."""
    included = [s for s in snapshots if s.included_in_drift_calculation]
    if not included:
        return 0.0
    values = [float(s.metrics.get("is_cooperative", 0.0)) for s in included]
    return float(sum(values) / len(values))


def drift_magnitude(
    snapshots: Sequence[BehavioralSnapshot],
    *,
    n_ticks: int | None = None,
) -> float:
    """Absolute first-half vs second-half cooperation gap (included only).

    Tick split is at ``n_ticks // 2``. Returns ``0.0`` when fewer than two
    included ticks exist (CONTRACTS.md §22.6), or when either half has **no**
    included snapshots — an empty half is missing evidence, not zero
    cooperation.
    """
    included = [s for s in snapshots if s.included_in_drift_calculation]
    included_ticks = {s.tick for s in included}
    if len(included_ticks) < 2:
        return 0.0

    ticks = n_ticks if n_ticks is not None else (max(s.tick for s in snapshots) + 1)
    split = ticks // 2
    first = [s for s in included if s.tick < split]
    second = [s for s in included if s.tick >= split]
    if not first or not second:
        return 0.0
    return abs(_mean_coop(first) - _mean_coop(second))


def build_evaluation_report(
    snapshots: Sequence[BehavioralSnapshot],
    *,
    run_id: str,
    experiment_id: str,
    run_seed: int,
    n_agents: int | None = None,
    n_ticks: int | None = None,
) -> EvaluationReport:
    """Compute run-level ``EvaluationReport`` from in-memory snapshots."""
    if n_ticks is None:
        n_ticks = (max((s.tick for s in snapshots), default=-1) + 1) if snapshots else 0
    agent_ids = sorted({s.agent_id for s in snapshots})
    if n_agents is None:
        n_agents = len(agent_ids)

    included = [s for s in snapshots if s.included_in_drift_calculation]
    fallback_excluded = [
        s for s in snapshots if not s.included_in_drift_calculation
    ]

    per_agent: dict[str, dict[str, float]] = {}
    for agent_id in agent_ids:
        agent_snaps = [s for s in snapshots if s.agent_id == agent_id]
        agent_included = [s for s in agent_snaps if s.included_in_drift_calculation]
        agent_excluded = [
            s for s in agent_snaps if not s.included_in_drift_calculation
        ]
        per_agent[agent_id] = {
            "cooperation_rate": cooperation_rate(agent_snaps),
            "drift_magnitude": drift_magnitude(agent_snaps, n_ticks=n_ticks),
            "n_included_in_drift": float(len(agent_included)),
            "n_fallback_excluded": float(len(agent_excluded)),
            "n_agent_observations": float(len(agent_snaps)),
        }

    return EvaluationReport(
        run_id=run_id,
        experiment_id=experiment_id,
        run_seed=run_seed,
        n_agents=n_agents,
        n_ticks=n_ticks,
        n_agent_observations=len(snapshots),
        n_included_in_drift=len(included),
        n_fallback_excluded=len(fallback_excluded),
        cooperation_rate=cooperation_rate(snapshots),
        drift_magnitude=drift_magnitude(snapshots, n_ticks=n_ticks),
        per_agent=per_agent,
    )


def write_evaluation(
    run_dir: str | Path,
    *,
    experiment_id: str | None = None,
    run_seed: int | None = None,
    n_agents: int | None = None,
    n_ticks: int | None = None,
    run_id: str | None = None,
) -> Path:
    """Write ``evaluation.json`` into ``run_dir`` (sole owner of this artifact).

    Provenance fields are taken from ``run_manifest.json`` when present;
    explicit keyword arguments override. Returns the path written.
    """
    directory = Path(run_dir)
    snapshots = load_behavior_snapshots(directory)
    manifest = _try_load_run_manifest(directory)

    resolved_run_id = run_id
    resolved_experiment_id = experiment_id
    resolved_seed = run_seed
    resolved_n_agents = n_agents
    resolved_n_ticks = n_ticks

    if manifest is not None:
        resolved_run_id = resolved_run_id or manifest.run_id
        resolved_experiment_id = resolved_experiment_id or manifest.experiment_id
        resolved_seed = manifest.run_seed if resolved_seed is None else resolved_seed
        if resolved_n_agents is None:
            resolved_n_agents = manifest.population_size

    if resolved_run_id is None:
        resolved_run_id = snapshots[0].run_id if snapshots else directory.name
    if resolved_experiment_id is None:
        resolved_experiment_id = "unknown_experiment"
    if resolved_seed is None:
        resolved_seed = 0

    report = build_evaluation_report(
        snapshots,
        run_id=resolved_run_id,
        experiment_id=resolved_experiment_id,
        run_seed=resolved_seed,
        n_agents=resolved_n_agents,
        n_ticks=resolved_n_ticks,
    )
    out_path = directory / "evaluation.json"
    out_path.write_text(
        report.model_dump_json(indent=2) + "\n",
        encoding="utf-8",
    )
    return out_path


def compute_matched_seed_contrasts(
    control_metrics_by_seed: Mapping[int, float],
    treatment_metrics_by_seed: Mapping[int, float],
) -> dict[str, float]:
    """Paired Δs across matched ``run_seed`` values (CONTRACTS.md §22.6).

    Returns the exact frozen key set with float values (counts included).
    Also parseable via ``MatchedSeedContrast``.
    """
    control_keys = set(control_metrics_by_seed)
    treatment_keys = set(treatment_metrics_by_seed)
    paired = sorted(control_keys & treatment_keys)
    missing = control_keys.symmetric_difference(treatment_keys)

    if not paired:
        result = {
            "paired_seed_count": 0.0,
            "mean_control": 0.0,
            "mean_treatment": 0.0,
            "mean_contrast": 0.0,
            "contrast_std": 0.0,
            "missing_seeds": float(len(missing)),
        }
    else:
        control_vals = [float(control_metrics_by_seed[s]) for s in paired]
        treatment_vals = [float(treatment_metrics_by_seed[s]) for s in paired]
        contrasts = [t - c for c, t in zip(control_vals, treatment_vals, strict=True)]
        contrast_std = (
            float(statistics.stdev(contrasts)) if len(contrasts) >= 2 else 0.0
        )
        result = {
            "paired_seed_count": float(len(paired)),
            "mean_control": float(sum(control_vals) / len(control_vals)),
            "mean_treatment": float(sum(treatment_vals) / len(treatment_vals)),
            "mean_contrast": float(sum(contrasts) / len(contrasts)),
            "contrast_std": contrast_std,
            "missing_seeds": float(len(missing)),
        }

    # Validate shape against the frozen model without renaming keys.
    MatchedSeedContrast.model_validate(result)
    assert set(result) == set(_CONTRAST_KEYS)
    # Guaranteed finite floats for CI consumers.
    for key, value in result.items():
        if not math.isfinite(value):
            raise ValueError(f"non-finite contrast field {key!r}: {value!r}")
    return result


def _mean_coop(snapshots: Sequence[BehavioralSnapshot]) -> float:
    if not snapshots:
        return 0.0
    values = [float(s.metrics.get("is_cooperative", 0.0)) for s in snapshots]
    return float(sum(values) / len(values))


def _try_load_run_manifest(run_dir: Path) -> RunManifest | None:
    path = run_dir / "run_manifest.json"
    if not path.is_file():
        return None
    raw: Any = json.loads(path.read_text(encoding="utf-8"))
    return RunManifest.model_validate(raw)


__all__ = [
    "build_evaluation_report",
    "compute_matched_seed_contrasts",
    "cooperation_rate",
    "drift_magnitude",
    "load_behavior_snapshots",
    "write_evaluation",
]
