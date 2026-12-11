"""Experiment controller — Phase 8 composition root (platform).

Owns run lifecycle and provenance manifests. Does **not** implement tick
phases, adapter physics, RNG draws beyond ledger derivation, or evaluation
math. Wires concretes, enforces ethics, invokes ``engine.run()`` once per
seed, then ``macro_eval.write_evaluation``.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import subprocess
import time
import warnings
from datetime import datetime, timezone
from pathlib import Path

from core.config import (
    SCHEMA_VERSION,
    ExperimentConfig,
    ExperimentManifest,
    RunManifest,
    SimulationConfig,
    load_experiment_config,
    load_simulation_config,
)
from core.engine import JsonlMetricsEmitter, SimulationEngine
from core.ethics import EthicsAuditGate, EthicsAuditRequiredError
from core.gateway import LLMGateway
from core.ledger import derive, derive_all, derive_stream_seed
from core.protocols import MemoryEngine, PolicyEngine
from environments.adapters.graph_adapter import GraphWorldAdapter
from environments.topology import TOPOLOGY_BY_NAME
from modules.behavior.observer import DefaultBehaviorObserver
from modules.evaluation.macro_eval import write_evaluation
from modules.memory.mock_memory import (
    FifoMemoryEngine,
    MockVectorMemoryEngine,
    NullMemoryEngine,
)
from modules.planning.mock_policy import Level0BaselinePolicy, MockLLMPolicy
from utils.logger import SimulationLogger

logger = logging.getLogger(__name__)

_REPO_ROOT = Path(__file__).resolve().parents[2]
_LOCKFILE_CANDIDATES: tuple[str, ...] = ("poetry.lock", "uv.lock", "pdm.lock")
# Documented fallback when no real lockfile is present (CONTRACTS.md §8).
LOCKFILE_FALLBACK_SOURCE = "pyproject.toml:[project].dependencies"
_RUN_ID_PATTERN = re.compile(r"^\d{8}T\d{6}Z_.+$")
_SCIENTIFIC_POPULATION_MIN = 10
_SCIENTIFIC_POPULATION_MAX = 30


class ExperimentController:
    """Composition root: configs → ethics → run dir → engine → evaluation."""

    def __init__(
        self,
        simulation: SimulationConfig,
        experiment: ExperimentConfig,
        *,
        runs_root: str | Path | None = None,
        repo_root: str | Path | None = None,
        ethics_approver: str | None = None,
        ethics_notes: str | None = None,
    ) -> None:
        self._simulation = simulation
        self._experiment = experiment
        self._repo_root = Path(repo_root) if repo_root is not None else _REPO_ROOT
        log_dir = simulation.logging.log_dir
        self._runs_root = (
            Path(runs_root)
            if runs_root is not None
            else (self._repo_root / log_dir)
        )
        self._ethics_approver = ethics_approver
        self._ethics_notes = ethics_notes
        self._pending_ethics_approval = False
        self._enforce_measurement_invariants()
        self._warn_population_if_needed()

    @classmethod
    def from_yaml(
        cls,
        simulation_path: str | Path,
        experiment_path: str | Path,
        *,
        runs_root: str | Path | None = None,
        repo_root: str | Path | None = None,
        ethics_approver: str | None = None,
        ethics_notes: str | None = None,
    ) -> ExperimentController:
        """Load YAML configs, validate via Pydantic, construct controller."""
        simulation = load_simulation_config(simulation_path)
        experiment = load_experiment_config(experiment_path)
        return cls(
            simulation,
            experiment,
            runs_root=runs_root,
            repo_root=repo_root,
            ethics_approver=ethics_approver,
            ethics_notes=ethics_notes,
        )

    @property
    def simulation_config(self) -> SimulationConfig:
        return self._simulation

    @property
    def experiment_config(self) -> ExperimentConfig:
        return self._experiment

    def run(self) -> list[Path]:
        """Execute one engine run per ``run_seed``. Returns run directories."""
        self._apply_ethics_gate()
        run_dirs: list[Path] = []
        for run_seed in self._experiment.run_seeds:
            run_dirs.append(self._run_one_seed(run_seed))
        return run_dirs

    def _apply_ethics_gate(self) -> None:
        """Consult EthicsAuditGate; optionally defer CLI approval until run dir exists."""
        attrs = self._experiment.demographic_persona_attributes
        needs_approval = bool(attrs) and not self._experiment.ethics_audit_approved

        if needs_approval and self._ethics_approver:
            # record_audit_approval requires an artifact directory (created per seed).
            self._pending_ethics_approval = True
            return

        EthicsAuditGate(self._experiment).check()

    def _run_one_seed(self, run_seed: int) -> Path:
        # ARTIFACT_OWNERSHIP: run_id = {YYYYMMDDTHHMMSSZ}_{experiment_id}
        # Multi-seed collisions advance to the next UTC second; never alter schema.
        run_id, run_dir, started_at = self._allocate_run_directory()

        if self._pending_ethics_approval:
            gate = EthicsAuditGate(self._experiment, artifact_dir=run_dir)
            gate.record_audit_approval(
                self._experiment.experiment_id,
                self._ethics_approver or "unknown",
                self._ethics_notes or "",
            )
            self._experiment = gate.experiment_config
            self._pending_ethics_approval = False

        stream_seeds = derive_all(run_seed)
        environment_rng = derive(run_seed, "environment_rng")
        init_rng = derive(run_seed, "agent_initialization_rng")
        mock_llm_parent_seed = derive_stream_seed(run_seed, "mock_llm_rng")

        lockfile_sha256, lockfile_source = compute_lockfile_sha256(self._repo_root)
        if lockfile_source == LOCKFILE_FALLBACK_SOURCE:
            logger.info(
                "lockfile_sha256 fallback source=%s (no poetry.lock/uv.lock/pdm.lock)",
                lockfile_source,
            )

        experiment_manifest = ExperimentManifest(
            schema_version=SCHEMA_VERSION,
            experiment_id=self._experiment.experiment_id,
            created_at_utc=started_at,
            experiment_config=self._experiment,
            simulation_config=self._simulation,
            condition_key=self._experiment.condition_key(),
        )
        _write_json(run_dir / "experiment_manifest.json", experiment_manifest)

        run_manifest = RunManifest(
            schema_version=SCHEMA_VERSION,
            taxonomy_version=self._simulation.taxonomy_version,
            run_id=run_id,
            experiment_id=self._experiment.experiment_id,
            run_seed=run_seed,
            stream_seeds=stream_seeds,
            git_sha=resolve_git_sha(self._repo_root),
            lockfile_sha256=lockfile_sha256,
            started_at_utc=started_at,
            ended_at_utc=None,
            model_id=self._experiment.model_id,
            prompt_version=self._experiment.prompt_version,
            prompt_template_sha256=compute_prompt_template_sha256(
                self._repo_root, self._experiment.prompt_version
            ),
            embedding_model_id=self._experiment.embedding_model_id,
            embedding_dimensions=self._experiment.embedding_dimensions,
            max_concurrency=self._simulation.max_concurrency,
            timeout_seconds=self._simulation.timeout_seconds,
            execution_mode=self._simulation.execution_mode,
            population_size=self._experiment.population_size,
            memory_type=self._experiment.memory_type,
            policy_type=self._experiment.policy_type,
            topology=self._experiment.topology,
            is_replay=False,
        )
        _write_json(run_dir / "run_manifest.json", run_manifest)

        agent_ids = _agent_ids(self._experiment.population_size)
        topology_cls = TOPOLOGY_BY_NAME[self._experiment.topology]
        topology = topology_cls(agent_ids, init_rng, self._experiment.topology_params)
        environment = GraphWorldAdapter(topology)
        environment.initialize(agent_ids, environment_rng)

        memory = _build_memory(self._experiment)
        gateway = LLMGateway.from_configs(
            self._experiment,
            self._simulation,
            run_dir=run_dir,
            mock_llm_parent_seed=mock_llm_parent_seed,
            run_seed=run_seed,
        )
        if self._simulation.execution_mode == "measurement" and gateway.cache_enabled:
            raise RuntimeError("measurement mode must disable gateway caching")

        policy = _build_policy(self._experiment, gateway=gateway, run_id=run_id)
        observer = DefaultBehaviorObserver()
        sim_logger = SimulationLogger(run_dir, self._simulation.logging)
        metrics = JsonlMetricsEmitter(sim_logger)

        engine = SimulationEngine(
            run_id=run_id,
            run_dir=run_dir,
            config=self._simulation,
            environment=environment,
            memory=memory,
            policy=policy,
            observer=observer,
            metrics=metrics,
            environment_rng=environment_rng,
            logger=sim_logger,
        )
        engine.run()

        write_evaluation(
            run_dir,
            experiment_id=self._experiment.experiment_id,
            run_seed=run_seed,
            n_agents=self._experiment.population_size,
            n_ticks=self._simulation.max_ticks,
            run_id=run_id,
        )

        ended_at = _utc_stamp()
        completed = run_manifest.model_copy(update={"ended_at_utc": ended_at})
        _write_json(run_dir / "run_manifest.json", completed)
        return run_dir

    def _allocate_run_directory(self) -> tuple[str, Path, str]:
        """Create ``runs/<YYYYMMDDTHHMMSSZ>_<experiment_id>/`` safely.

        If that path already exists (same UTC second), wait until the clock
        advances to a new second and retry. Does not append seeds/counters.
        """
        self._runs_root.mkdir(parents=True, exist_ok=True)
        while True:
            started_at = _utc_stamp()
            run_id = f"{started_at}_{self._experiment.experiment_id}"
            if not _RUN_ID_PATTERN.match(run_id):
                raise RuntimeError(f"invalid run_id format: {run_id!r}")
            run_dir = self._runs_root / run_id
            try:
                run_dir.mkdir(parents=False, exist_ok=False)
            except FileExistsError:
                _wait_until_utc_second_changes(started_at)
                continue
            return run_id, run_dir, started_at

    def _enforce_measurement_invariants(self) -> None:
        """Measurement: frozen configs + no semantic cache (gateway enforces)."""
        if self._simulation.execution_mode != "measurement":
            return
        # Configs are Pydantic frozen models; refuse any in-place mutation path.
        if not self._simulation.model_config.get("frozen"):
            raise RuntimeError("measurement mode requires frozen SimulationConfig")
        if not self._experiment.model_config.get("frozen"):
            raise RuntimeError("measurement mode requires frozen ExperimentConfig")

    def _warn_population_if_needed(self) -> None:
        if self._simulation.run_profile != "experiment":
            return
        n = self._experiment.population_size
        if _SCIENTIFIC_POPULATION_MIN <= n <= _SCIENTIFIC_POPULATION_MAX:
            return
        message = (
            f"run_profile=experiment population_size={n} is outside the "
            f"scientific MVP range "
            f"[{_SCIENTIFIC_POPULATION_MIN}, {_SCIENTIFIC_POPULATION_MAX}]; "
            "smoke defaults (N=5) are not the scientific population"
        )
        warnings.warn(message, UserWarning, stacklevel=2)
        logger.warning(message)


def compute_lockfile_sha256(repo_root: str | Path) -> tuple[str, str]:
    """Return ``(sha256_hex, source_label)`` for dependency provenance.

    Preference order (CONTRACTS.md §8): ``poetry.lock``, ``uv.lock``,
    ``pdm.lock``. If none exist, hash the canonical ``pyproject.toml``
    ``[project] dependencies`` block and label the fallback.
    """
    root = Path(repo_root)
    for name in _LOCKFILE_CANDIDATES:
        path = root / name
        if path.is_file():
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            return digest, name

    pyproject = root / "pyproject.toml"
    if not pyproject.is_file():
        raise FileNotFoundError(
            "no lockfile (poetry.lock/uv.lock/pdm.lock) and no pyproject.toml "
            "for dependency-hash fallback"
        )
    block = _extract_project_dependencies_block(pyproject.read_text(encoding="utf-8"))
    digest = hashlib.sha256(block.encode("utf-8")).hexdigest()
    return digest, LOCKFILE_FALLBACK_SOURCE


def compute_prompt_template_sha256(repo_root: str | Path, prompt_version: str) -> str:
    """Hash canonical prompt templates, or UTF-8 ``prompt_version`` if absent."""
    prompts_dir = Path(repo_root) / "prompts"
    if prompts_dir.is_dir():
        files = sorted(p for p in prompts_dir.rglob("*") if p.is_file())
        if files:
            hasher = hashlib.sha256()
            for path in files:
                hasher.update(path.as_posix().encode("utf-8"))
                hasher.update(b"\0")
                hasher.update(path.read_bytes())
                hasher.update(b"\0")
            return hasher.hexdigest()
    return hashlib.sha256(prompt_version.encode("utf-8")).hexdigest()


def resolve_git_sha(repo_root: str | Path) -> str:
    """Return HEAD SHA or ``UNKNOWN`` when git metadata is unavailable."""
    try:
        completed = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=str(repo_root),
            check=False,
            capture_output=True,
            text=True,
            timeout=5,
        )
    except (OSError, subprocess.SubprocessError):
        return "UNKNOWN"
    if completed.returncode != 0:
        return "UNKNOWN"
    sha = completed.stdout.strip()
    return sha if sha else "UNKNOWN"


def _build_memory(experiment: ExperimentConfig) -> MemoryEngine:
    if experiment.memory_type == "null":
        return NullMemoryEngine()
    if experiment.memory_type == "fifo":
        return FifoMemoryEngine(capacity=experiment.fifo_memory_capacity)
    if experiment.memory_type == "vector":
        return MockVectorMemoryEngine(
            embedding_dimensions=experiment.embedding_dimensions,
            embedding_model_id=experiment.embedding_model_id,
            capacity=experiment.fifo_memory_capacity,
        )
    raise ValueError(f"unsupported memory_type: {experiment.memory_type!r}")


def _build_policy(
    experiment: ExperimentConfig,
    *,
    gateway: LLMGateway,
    run_id: str,
) -> PolicyEngine:
    if experiment.policy_type == "mock_llm":
        return MockLLMPolicy(
            gateway,
            run_id=run_id,
            model_id=experiment.model_id,
            prompt_version=experiment.prompt_version,
        )
    if experiment.policy_type == "level0_baseline":
        return Level0BaselinePolicy()
    raise ValueError(f"unsupported policy_type: {experiment.policy_type!r}")


def _agent_ids(population_size: int) -> list[str]:
    return [f"agent_{index}" for index in range(population_size)]


def _extract_project_dependencies_block(text: str) -> str:
    """Return the canonical ``[project] dependencies = [...]`` block text."""
    lines = text.splitlines(keepends=True)
    in_project = False
    capturing = False
    captured: list[str] = []
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            section = stripped[1:-1].strip()
            if capturing:
                break
            in_project = section == "project"
            continue
        if not in_project:
            continue
        if not capturing and stripped.startswith("dependencies"):
            capturing = True
            captured.append(line)
            if "]" in stripped and stripped.index("]") > stripped.index("["):
                break
            continue
        if capturing:
            captured.append(line)
            if stripped == "]":
                break
    if not captured:
        raise ValueError("pyproject.toml missing [project] dependencies block")
    return "".join(captured)


def _write_json(path: Path, model: object) -> None:
    payload = model.model_dump(mode="json")  # type: ignore[attr-defined]
    path.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


def _utc_stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def _wait_until_utc_second_changes(current_stamp: str) -> None:
    """Block until wall-clock UTC second differs from ``current_stamp``."""
    while _utc_stamp() == current_stamp:
        time.sleep(0.01)


__all__ = [
    "EthicsAuditRequiredError",
    "ExperimentController",
    "LOCKFILE_FALLBACK_SOURCE",
    "compute_lockfile_sha256",
    "compute_prompt_template_sha256",
    "resolve_git_sha",
]
