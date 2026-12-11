# 15 — Controller and CLI

The **controller** books the laboratory room. The **CLI** is a thin doorbell.

Neither one should reinvent the 9-phase tick loop. That loop lives only in `SimulationEngine` ([08_SIMULATION_ENGINE.md](08_SIMULATION_ENGINE.md)).

**Code homes:**

- `src/core/controller.py` — `ExperimentController`
- `run_simulation.py` — command-line entry at the repo root

> **SAFE TO MODIFY AS A STUDENT**  
> Rarely. Prefer changing configs and student modules. Factory branches for *new* memory/policy types need supervisor + contract updates.

> **DO NOT MODIFY WITHOUT SUPERVISOR / CONTRACT CHANGE**  
> Composition-root responsibilities, manifest sole-writer rules, measurement cache refusal, run-id allocation schema, and “controller must not implement the 9-phase loop.”

---

## Mental model: composition root

`ExperimentController` **wires objects** and runs lifecycle paperwork:

```text
YAML configs
  → ethics gate
  → allocate run directory
  → derive RNG streams
  → write manifests
  → build topology + adapter + memory + gateway + policy + observer
  → engine.run()          # ← science dynamics happen here
  → write_evaluation(...)
  → patch ended_at_utc on run_manifest
```

It does **not** shuffle agents, validate moves, or call `observe` itself. It constructs collaborators and starts the engine once per seed.

---

## Construction

### `ExperimentController(simulation, experiment, ...)`

Optional knobs: `runs_root`, `repo_root`, `ethics_approver`, `ethics_notes`.

### `ExperimentController.from_yaml(simulation_path, experiment_path, ...)`

Loads YAML through Pydantic loaders (`load_simulation_config` / `load_experiment_config`), then constructs the controller.

### `run() -> list[Path]`

One engine execution **per** `experiment.run_seeds` entry. Returns the list of run directories created.

---

## Per-seed pipeline (`_run_one_seed`)

Walk this slowly once; it is the map of “who owns what.”

1. **Allocate** `runs/{YYYYMMDDTHHMMSSZ}_{experiment_id}/`  
   - If the path already exists (same UTC second collision), wait until the UTC second advances and retry.  
   - Do not append seed numbers or counters to the schema.
2. **Ethics** — if demographic persona attributes need approval and a CLI approver was supplied, record audit into the new run dir; otherwise `EthicsAuditGate.check()`.
3. **Derive streams** — `derive_all(run_seed)`, plus concrete RNGs for environment / init, and `mock_llm_parent_seed = derive_stream_seed(run_seed, "mock_llm_rng")`.
4. **Write manifests** — `experiment_manifest.json` and `run_manifest.json` (controller is sole writer). Provenance helpers fill `git_sha`, `lockfile_sha256`, `prompt_template_sha256`.
5. **Agents** — `agent_0 .. agent_{N-1}` from `population_size`.
6. **World** — `TOPOLOGY_BY_NAME[topology]` → topology instance → `GraphWorldAdapter` → `initialize`.
7. **Memory** — `_build_memory(experiment)`.
8. **Gateway** — `LLMGateway.from_configs(..., run_seed=..., mock_llm_parent_seed=...)`.  
   - **Measurement refuses cache:** if `execution_mode == "measurement"` and `gateway.cache_enabled`, raise `RuntimeError`.
9. **Policy** — `_build_policy(experiment, gateway=..., run_id=...)`.
10. **Observer** — `DefaultBehaviorObserver()`.
11. **Logger + metrics emitter** — then construct `SimulationEngine` and call **`engine.run()`**.
12. **`write_evaluation(...)`** with experiment id, seed, N, ticks, run id.
13. **Patch** `run_manifest.ended_at_utc` and rewrite the manifest.

---

## Factories (what YAML strings become)

### `_build_memory`

| `memory_type` | Class |
|---------------|-------|
| `null` | `NullMemoryEngine` |
| `fifo` | `FifoMemoryEngine(capacity=fifo_memory_capacity)` |
| `vector` | `MockVectorMemoryEngine(dims, embedding_model_id, capacity=fifo_memory_capacity)` |

Details: [09_MEMORY_MODULES.md](09_MEMORY_MODULES.md).

### `_build_policy`

| `policy_type` | Class |
|---------------|-------|
| `mock_llm` | `MockLLMPolicy(gateway, run_id, model_id, prompt_version)` |
| `level0_baseline` | `Level0BaselinePolicy()` (gateway unused) |

Details: [10_PLANNING_MODULES.md](10_PLANNING_MODULES.md).

Unsupported type strings raise `ValueError`.

---

## Provenance helpers

| Helper | Purpose |
|--------|---------|
| `compute_lockfile_sha256(repo_root)` | Prefer `poetry.lock` / `uv.lock` / `pdm.lock`; else hash `pyproject.toml` `[project] dependencies` block |
| `compute_prompt_template_sha256(repo_root, prompt_version)` | Hash `prompts/` files if present; else hash the `prompt_version` string |
| `resolve_git_sha(repo_root)` | `git rev-parse HEAD`, or `"UNKNOWN"` |

These values land in `run_manifest.json` so a paper can cite software identity.

---

## CLI: `run_simulation.py`

Thin client: parse args → `ExperimentController.from_yaml` → `run()` → print run dirs → exit code.

### Defaults (development smoke)

From the script docstring and README: **5 agents, 10 ticks** via `configs/default_simulation.yaml` and `configs/default_experiment.yaml`. That is **not** the scientific MVP population range (`N ∈ [10, 30]` under `run_profile=experiment`).

### Flags

| Flag | Meaning |
|------|---------|
| `--simulation-config` | Path to `SimulationConfig` YAML |
| `--experiment-config` | Path to `ExperimentConfig` YAML |
| `--runs-root` | Override runs directory root |
| `--ethics-approver` | Human approver id when demographics require audit |
| `--ethics-notes` | Notes stored with approval |
| `-v` / `--verbose` | INFO logging |

### Exit codes

| Code | Meaning |
|------|---------|
| `0` | Success |
| `1` | Simulation / unexpected failure |
| `2` | Ethics gate refused (`EthicsAuditRequiredError`) |

---

## Actual commands (from README)

Install:

```bash
pip install -e ".[dev]"
```

Smoke run:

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

Ethics gate when demographic persona attributes need approval:

```bash
python run_simulation.py \
  --experiment-config path/to/demographic_experiment.yaml \
  --ethics-approver "approver-id" \
  --ethics-notes "IRB ref / justification"
```

Without approval, the controller refuses the run.

Tests:

```bash
pytest
```

---

## Controller must not implement the 9-phase loop

If you find yourself copy-pasting `perceive → retrieve → propose → …` into `controller.py`, stop.

| Layer | Owns |
|-------|------|
| CLI | argv, exit codes |
| Controller | wiring, ethics, manifests, one `engine.run()` per seed, then evaluation |
| Engine | 9-phase tick dynamics |
| Replay | reconstruction / execution replay without planning |
| Evaluation | post-hoc `evaluation.json` |

Keeping those borders clear is how students can swap memory/planning without rewriting the laboratory.

---

## Where to go next

- End-to-end story: [16_END_TO_END_EXECUTION_TRACE.md](16_END_TO_END_EXECUTION_TRACE.md)
- Engine phases: [08_SIMULATION_ENGINE.md](08_SIMULATION_ENGINE.md)
- Student modules: [09_MEMORY_MODULES.md](09_MEMORY_MODULES.md) · [10_PLANNING_MODULES.md](10_PLANNING_MODULES.md) · [11_BEHAVIOR_AND_OBSERVATION.md](11_BEHAVIOR_AND_OBSERVATION.md) · [13_EVALUATION.md](13_EVALUATION.md)
- Gateway measurement rules: [12_GATEWAY_AND_MOCK_LLM.md](12_GATEWAY_AND_MOCK_LLM.md)
- Guide index: [README.md](README.md)
