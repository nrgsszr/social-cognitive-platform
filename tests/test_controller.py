"""Phase 8 — controller / CLI / provenance / ethics E2E tests."""

from __future__ import annotations

import hashlib
import json
import re
import warnings
from pathlib import Path

import pytest

from core.config import (
    ExperimentConfig,
    SimulationConfig,
    load_experiment_config,
    load_simulation_config,
)
from core.controller import (
    LOCKFILE_FALLBACK_SOURCE,
    EthicsAuditRequiredError,
    ExperimentController,
    _extract_project_dependencies_block,
    compute_lockfile_sha256,
    compute_prompt_template_sha256,
    resolve_git_sha,
)
from core.ledger import derive_all

ROOT = Path(__file__).resolve().parents[1]
CONFIGS = ROOT / "configs"
SRC = ROOT / "src"

_RUN_ID_RE = re.compile(r"^(\d{8}T\d{6}Z)_(.+)$")


def _smoke_configs(
    *,
    max_ticks: int = 2,
    population_size: int = 3,
    run_profile: str = "smoke",
    **exp_overrides: object,
) -> tuple[SimulationConfig, ExperimentConfig]:
    sim = load_simulation_config(CONFIGS / "default_simulation.yaml")
    exp = load_experiment_config(CONFIGS / "default_experiment.yaml")
    sim_data = sim.model_dump()
    sim_data["max_ticks"] = max_ticks
    sim_data["run_profile"] = run_profile
    sim = SimulationConfig.model_validate(sim_data)
    exp_data = exp.model_dump()
    exp_data["population_size"] = population_size
    exp_data.update(exp_overrides)
    exp = ExperimentConfig.model_validate(exp_data)
    return sim, exp


def _assert_frozen_run_id(run_dir: Path, experiment_id: str) -> str:
    match = _RUN_ID_RE.fullmatch(run_dir.name)
    assert match is not None, f"run_id/dir name must be {{UTC}}_{{experiment_id}}: {run_dir.name}"
    assert match.group(2) == experiment_id
    # No seed/counter/UUID suffixes after experiment_id.
    assert run_dir.name == f"{match.group(1)}_{experiment_id}"
    return run_dir.name


def test_controller_smoke_writes_full_artifact_set(tmp_path: Path) -> None:
    sim, exp = _smoke_configs()
    controller = ExperimentController(sim, exp, runs_root=tmp_path, repo_root=ROOT)
    run_dirs = controller.run()
    assert len(run_dirs) == 1
    run_dir = run_dirs[0]
    run_id = _assert_frozen_run_id(run_dir, exp.experiment_id)

    expected = {
        "experiment_manifest.json",
        "run_manifest.json",
        "events.jsonl",
        "behavior.jsonl",
        "evaluation.json",
        "cost_logs.csv",
    }
    present = {path.name for path in run_dir.iterdir() if path.is_file()}
    assert expected <= present
    assert "ethics_audit.json" not in present

    run_manifest = json.loads((run_dir / "run_manifest.json").read_text(encoding="utf-8"))
    assert run_manifest["run_id"] == run_id
    assert run_manifest["ended_at_utc"] is not None
    assert run_manifest["run_seed"] == 42
    assert run_manifest["stream_seeds"] == derive_all(42)
    assert run_manifest["execution_mode"] == "measurement"
    assert run_manifest["population_size"] == 3
    assert run_manifest["max_concurrency"] == sim.max_concurrency
    assert run_manifest["timeout_seconds"] == sim.timeout_seconds
    assert run_manifest["schema_version"] == "1.0.0"
    assert run_manifest["taxonomy_version"] == sim.taxonomy_version
    assert run_manifest["embedding_model_id"] == exp.embedding_model_id
    assert run_manifest["embedding_dimensions"] == exp.embedding_dimensions
    assert run_manifest["prompt_template_sha256"] == compute_prompt_template_sha256(
        ROOT, exp.prompt_version
    )
    lock_sha, lock_src = compute_lockfile_sha256(ROOT)
    assert run_manifest["lockfile_sha256"] == lock_sha
    assert lock_src == LOCKFILE_FALLBACK_SOURCE
    assert run_manifest["git_sha"] == resolve_git_sha(ROOT)

    experiment_manifest = json.loads(
        (run_dir / "experiment_manifest.json").read_text(encoding="utf-8")
    )
    assert experiment_manifest["condition_key"] == exp.condition_key()
    assert experiment_manifest["experiment_id"] == exp.experiment_id

    evaluation = json.loads((run_dir / "evaluation.json").read_text(encoding="utf-8"))
    assert evaluation["run_seed"] == 42
    assert evaluation["run_id"] == run_id
    assert evaluation["n_agents"] == 3


def test_multi_seed_run_id_format_and_collision_safety(tmp_path: Path) -> None:
    """Each seed gets a distinct frozen run_id; seeds live only in the manifest."""
    sim, exp = _smoke_configs(
        max_ticks=1,
        population_size=2,
        experiment_id="multi_seed_fmt",
        run_seeds=[7, 11, 13],
    )
    run_dirs = ExperimentController(sim, exp, runs_root=tmp_path, repo_root=ROOT).run()
    assert len(run_dirs) == 3
    names = [d.name for d in run_dirs]
    assert len(set(names)) == 3

    seeds_seen: list[int] = []
    for run_dir, expected_seed in zip(run_dirs, [7, 11, 13], strict=True):
        run_id = _assert_frozen_run_id(run_dir, "multi_seed_fmt")
        manifest = json.loads((run_dir / "run_manifest.json").read_text(encoding="utf-8"))
        assert manifest["run_id"] == run_id == run_dir.name
        assert manifest["run_seed"] == expected_seed
        seeds_seen.append(manifest["run_seed"])

        evaluation = json.loads((run_dir / "evaluation.json").read_text(encoding="utf-8"))
        assert evaluation["run_id"] == run_id
        assert evaluation["run_seed"] == expected_seed

        # Artifact payloads must use the directory name as run_id.
        for line in (run_dir / "behavior.jsonl").read_text(encoding="utf-8").splitlines():
            if line.strip():
                assert json.loads(line)["run_id"] == run_id
        for line in (run_dir / "events.jsonl").read_text(encoding="utf-8").splitlines():
            if line.strip():
                assert json.loads(line)["run_id"] == run_id

    assert seeds_seen == [7, 11, 13]


def test_run_id_collision_advances_utc_second(tmp_path: Path) -> None:
    """Pre-occupied identifier forces wait/advance rather than schema change."""
    from core.controller import _utc_stamp

    sim, exp = _smoke_configs(
        max_ticks=1,
        population_size=2,
        experiment_id="collision_probe",
        run_seeds=[1],
    )
    occupied = tmp_path / f"{_utc_stamp()}_collision_probe"
    occupied.mkdir()
    run_dir = ExperimentController(sim, exp, runs_root=tmp_path, repo_root=ROOT).run()[0]
    assert run_dir != occupied
    _assert_frozen_run_id(run_dir, "collision_probe")
    assert run_dir.name != occupied.name


def test_controller_ethics_refusal_without_approval(tmp_path: Path) -> None:
    sim, exp = _smoke_configs(demographic_persona_attributes=["age_band"])
    controller = ExperimentController(sim, exp, runs_root=tmp_path, repo_root=ROOT)
    with pytest.raises(EthicsAuditRequiredError):
        controller.run()
    assert list(tmp_path.iterdir()) == []


def test_controller_ethics_approval_writes_artifact(tmp_path: Path) -> None:
    sim, exp = _smoke_configs(demographic_persona_attributes=["age_band"])
    controller = ExperimentController(
        sim,
        exp,
        runs_root=tmp_path,
        repo_root=ROOT,
        ethics_approver="reviewer-1",
        ethics_notes="approved for smoke",
    )
    run_dir = controller.run()[0]
    ethics_path = run_dir / "ethics_audit.json"
    assert ethics_path.is_file()
    payload = json.loads(ethics_path.read_text(encoding="utf-8"))
    assert payload["approver"] == "reviewer-1"
    assert payload["demographic_persona_attributes"] == ["age_band"]


def test_population_warning_for_experiment_profile_outside_range(tmp_path: Path) -> None:
    sim, exp = _smoke_configs(run_profile="experiment", population_size=5)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        ExperimentController(sim, exp, runs_root=tmp_path, repo_root=ROOT)
    messages = [str(item.message) for item in caught if issubclass(item.category, UserWarning)]
    assert any("population_size=5" in msg for msg in messages)
    assert any("[10, 30]" in msg for msg in messages)


def test_smoke_profile_population_five_does_not_warn(tmp_path: Path) -> None:
    sim, exp = _smoke_configs(run_profile="smoke", population_size=5)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        ExperimentController(sim, exp, runs_root=tmp_path, repo_root=ROOT)
    pop_warnings = [
        item
        for item in caught
        if issubclass(item.category, UserWarning) and "population_size" in str(item.message)
    ]
    assert pop_warnings == []


def test_measurement_mode_gateway_cache_disabled(tmp_path: Path) -> None:
    sim, exp = _smoke_configs(max_ticks=1, population_size=2)
    assert sim.execution_mode == "measurement"
    run_dir = ExperimentController(sim, exp, runs_root=tmp_path, repo_root=ROOT).run()[0]
    import csv

    with (run_dir / "cost_logs.csv").open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert rows
    assert all(row["cache_hit"] == "false" for row in rows)


def test_dependency_provenance_uses_pyproject_fallback() -> None:
    """CI installs via pip/pyproject; no fake lockfile may claim provenance."""
    assert not (ROOT / "poetry.lock").exists()
    assert not (ROOT / "uv.lock").exists()
    assert not (ROOT / "pdm.lock").exists()

    digest, source = compute_lockfile_sha256(ROOT)
    assert source == LOCKFILE_FALLBACK_SOURCE

    block = _extract_project_dependencies_block(
        (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    )
    expected = hashlib.sha256(block.encode("utf-8")).hexdigest()
    assert digest == expected
    assert "dependencies" in block
    assert "pydantic" in block


def test_run_manifest_records_actual_dependency_provenance(tmp_path: Path) -> None:
    sim, exp = _smoke_configs(max_ticks=1, population_size=2)
    run_dir = ExperimentController(sim, exp, runs_root=tmp_path, repo_root=ROOT).run()[0]
    manifest = json.loads((run_dir / "run_manifest.json").read_text(encoding="utf-8"))
    digest, source = compute_lockfile_sha256(ROOT)
    assert source == LOCKFILE_FALLBACK_SOURCE
    assert manifest["lockfile_sha256"] == digest


def test_cli_import_boundary() -> None:
    """run_simulation.py may only depend on core.controller (and stdlib)."""
    import ast

    tree = ast.parse((ROOT / "run_simulation.py").read_text(encoding="utf-8"))
    allowed = {"core.controller"}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module and node.module.startswith("core"):
            assert node.module in allowed, node.module
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.startswith("core"):
                    assert alias.name in allowed, alias.name


def test_controller_contains_no_tick_phase_loop() -> None:
    source = (SRC / "core" / "controller.py").read_text(encoding="utf-8")
    assert "collect_perceptions" not in source
    assert "plan_actions" not in source
    assert "step_world" not in source
    assert "for tick in" not in source
