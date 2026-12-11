"""Phase 7 evaluation tests — run-level metrics and matched-seed contrasts."""

from __future__ import annotations

from pathlib import Path

from core.config import RunManifest
from core.schemas import BehavioralSnapshot, EvaluationReport, FailureReason
from modules.evaluation.macro_eval import (
    build_evaluation_report,
    compute_matched_seed_contrasts,
    write_evaluation,
)


def _snap(
    *,
    run_id: str = "run_eval",
    agent_id: str = "a",
    tick: int,
    included: bool = True,
    origin: str = "policy",
    coop: float = 0.0,
    fallback: float = 0.0,
    executed: str | None = "wait",
    failure: FailureReason | None = None,
) -> BehavioralSnapshot:
    return BehavioralSnapshot(
        run_id=run_id,
        agent_id=agent_id,
        tick=tick,
        action_origin=origin,  # type: ignore[arg-type]
        included_in_drift_calculation=included,
        proposed_action_type=executed or "wait",  # type: ignore[arg-type]
        success=True,
        executed_action_type=executed,  # type: ignore[arg-type]
        failure_reason=failure,
        metrics={"is_cooperative": coop, "used_fallback": fallback},
    )


def test_evaluation_report_run_level_scalars_and_nested_per_agent() -> None:
    snaps = [
        _snap(agent_id="a", tick=0, coop=1.0, executed="speak"),
        _snap(agent_id="b", tick=0, coop=0.0, executed="wait"),
        _snap(agent_id="a", tick=1, coop=1.0, executed="speak"),
        _snap(agent_id="b", tick=1, coop=0.0, executed="wait"),
        _snap(
            agent_id="a",
            tick=2,
            included=False,
            origin="fallback",
            coop=0.0,
            fallback=1.0,
            failure=FailureReason.LLM_TIMEOUT,
        ),
    ]
    report = build_evaluation_report(
        snaps,
        run_id="run_eval",
        experiment_id="exp",
        run_seed=7,
        n_agents=2,
        n_ticks=3,
    )
    assert isinstance(report, EvaluationReport)
    assert report.n_agent_observations == 5
    assert report.n_included_in_drift == 4
    assert report.n_fallback_excluded == 1
    assert report.cooperation_rate == 0.5
    assert "a" in report.per_agent
    assert "b" in report.per_agent
    # Nested detail only — not independent replicates.
    assert report.per_agent["a"]["cooperation_rate"] == 1.0
    assert report.per_agent["b"]["cooperation_rate"] == 0.0


def test_write_evaluation_is_sole_artifact_owner(tmp_path: Path) -> None:
    snaps = [
        _snap(tick=0, coop=1.0, executed="speak"),
        _snap(tick=1, coop=1.0, executed="speak"),
    ]
    behavior = tmp_path / "behavior.jsonl"
    with behavior.open("w", encoding="utf-8") as handle:
        for snap in snaps:
            handle.write(snap.model_dump_json())
            handle.write("\n")

    manifest = RunManifest(
        taxonomy_version="phase1-closed-v1",
        run_id="20260910T000000Z_eval",
        experiment_id="default_smoke",
        run_seed=42,
        stream_seeds={
            "environment_rng": 1,
            "conflict_resolution_rng": 2,
            "agent_initialization_rng": 3,
            "mock_llm_rng": 4,
        },
        git_sha="UNKNOWN",
        lockfile_sha256="abc",
        started_at_utc="20260910T000000Z",
        model_id="mock-llm-v1",
        prompt_version="v1",
        prompt_template_sha256="def",
        embedding_model_id="mock-emb-v1",
        embedding_dimensions=8,
        max_concurrency=4,
        timeout_seconds=5.0,
        execution_mode="measurement",
        population_size=1,
        memory_type="fifo",
        policy_type="mock_llm",
        topology="complete",
    )
    (tmp_path / "run_manifest.json").write_text(
        manifest.model_dump_json(indent=2) + "\n",
        encoding="utf-8",
    )

    out = write_evaluation(tmp_path)
    assert out == tmp_path / "evaluation.json"
    loaded = EvaluationReport.model_validate_json(out.read_text(encoding="utf-8"))
    assert loaded.run_id == "20260910T000000Z_eval"
    assert loaded.experiment_id == "default_smoke"
    assert loaded.run_seed == 42
    assert loaded.cooperation_rate == 1.0
    assert loaded.drift_magnitude == 0.0


def test_compute_matched_seed_contrasts_exact_keys() -> None:
    control = {1: 0.2, 2: 0.4, 3: 0.6}
    treatment = {2: 0.5, 3: 0.7, 4: 0.9}
    result = compute_matched_seed_contrasts(control, treatment)
    assert set(result) == {
        "paired_seed_count",
        "mean_control",
        "mean_treatment",
        "mean_contrast",
        "contrast_std",
        "missing_seeds",
    }
    assert result["paired_seed_count"] == 2.0
    assert result["missing_seeds"] == 2.0
    assert abs(result["mean_control"] - 0.5) < 1e-9
    assert abs(result["mean_treatment"] - 0.6) < 1e-9
    assert abs(result["mean_contrast"] - 0.1) < 1e-9
    assert result["contrast_std"] >= 0.0


def test_compute_matched_seed_contrasts_empty_pairs() -> None:
    result = compute_matched_seed_contrasts({1: 0.1}, {2: 0.2})
    assert result["paired_seed_count"] == 0.0
    assert result["mean_contrast"] == 0.0
    assert result["contrast_std"] == 0.0
    assert result["missing_seeds"] == 2.0
