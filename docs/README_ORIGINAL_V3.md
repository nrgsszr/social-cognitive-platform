# Cognitive extension — version 0.3.0

Start with **[QUICK_START_FA.md](QUICK_START_FA.md)** and the detailed
**[Persian cognitive guide](docs/COGNITIVE_GUIDE_FA.md)**.

New: per-agent cognitive state, attributed beliefs, observation attention, memory
screening, contextual goal generation, evidence-based goal progress and expiry,
four interchangeable architectures, fixed/dynamic selection, paired benchmarks,
and identical-input decision probes. Reference components are deterministic rules,
not real LLM calls. The original V2 baseline remains available and is the default
unless `cognitive_architecture.enabled: true` is configured.

```bash
python -m pip install -e '.[dev]'
python run_social_simulation.py --config configs/social_cognitive_dynamic.yaml
python run_cognitive_comparison.py --output runs/comparison_01
python run_cognitive_probes.py --output runs/probes_01
python -m pytest -q
```

Files below and the older audit documents describe the supplied V2 baseline;
the V3 guide and validation report describe this extension.


---

## Historical baseline documentation

# Generative Agents Lab

Cognition-blind discrete-tick multi-agent simulation laboratory (Phase 1 MVP).

## Requirements

- Python >=3.11,<3.14
- See `pyproject.toml` for runtime and dev dependencies

## Install

```bash
pip install -e ".[dev]"
```

Dependency provenance for `run_manifest.lockfile_sha256` follows CONTRACTS.md:
hash `poetry.lock` / `uv.lock` / `pdm.lock` when present; otherwise SHA-256 of the
canonical `pyproject.toml` `[project] dependencies` block. This repository
installs via unlocked pip/pyproject (no lockfile checked in), so manifests use
that documented fallback.

## Development smoke run (5 agents, 10 ticks)

Defaults in `configs/default_simulation.yaml` and `configs/default_experiment.yaml`
are the **development smoke** profile (`population_size=5`, `max_ticks=10`).
This is **not** the scientific MVP population (`N ∈ [10, 30]` under
`run_profile=experiment`).

```bash
python run_simulation.py
```

Optional flags:

```bash
python run_simulation.py \
  --simulation-config configs/default_simulation.yaml \
  --experiment-config configs/default_experiment.yaml \
  --runs-root runs \
  -v
```

Ethics gate (demographic persona attributes):

```bash
python run_simulation.py \
  --experiment-config path/to/demographic_experiment.yaml \
  --ethics-approver "approver-id" \
  --ethics-notes "IRB ref / justification"
```

Without approval, the controller refuses the run (`EthicsAuditRequiredError`).

## Run directory artifacts

Each seed writes `runs/<utc_timestamp>_<experiment_id>/` containing:

| File | Writer |
|---|---|
| `experiment_manifest.json` | `ExperimentController` |
| `run_manifest.json` | `ExperimentController` |
| `events.jsonl` | Engine via logger |
| `behavior.jsonl` | Engine |
| `evaluation.json` | `macro_eval.py` |
| `cost_logs.csv` | Gateway / CostGate |
| `ethics_audit.json` | `EthicsAuditGate` (when approval is recorded) |

## Tests / CI

```bash
pytest
```

CI (`.github/workflows/ci.yml`) installs dependencies and runs the full suite,
including contracts, engine, scientific regression, and MockLLM double-run
determinism smoke tests.

## Architecture

Authoritative freeze documents live under `docs/`:

- `ARCHITECTURE.md`
- `CONTRACTS.md`
- `ARTIFACT_OWNERSHIP.md`
- `MODULE_DEPENDENCIES.md`
- `IMPLEMENTATION_PLAN.md`
- `FREEZE_MATRIX.md`
- `DATA_FLOW.md`

The engine is independently usable without the CLI/controller. The controller
is wiring + provenance only; it does not implement the 9-phase tick loop.

---

## Social Cognitive Platform V2

The primary new research path is the controlled Twitter/X-like synthetic environment described in `docs/ARCHITECTURE_SOCIAL_V2.md`. Run it with:

```bash
python run_social_simulation.py --config configs/social_v2_baseline.yaml
```

No real social-media accounts/APIs are used. The social population contains only configured platform agents.
