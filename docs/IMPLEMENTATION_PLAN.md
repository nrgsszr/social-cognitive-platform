# Implementation Plan — Agreed Phase Boundaries

**Status:** **STEP 1 = APPROVED** — authoritative baseline (2026-09-09).  
**Current position:** Step 1 complete. Phase 2 has **not** started.  
**Next action:** Wait for an explicit Step 2 implementation prompt. Do not create source files until then.

Do not silently redefine these phases. The first freeze wrongly placed the controller with the engine and split evaluation from scientific regression. That numbering is withdrawn.

```
Step 1  Architecture & Contract Freeze          ← APPROVED (docs only; closed)
Phase 2 Foundation / Contracts                  ← next, only after explicit Step 2 prompt
Phase 3 Infrastructure
Phase 4 Environment / Topology
Phase 5 Simulation Engine
Phase 6 Student Modules
Phase 7 Evaluation / Replay / Scientific Regression
Phase 8 Controller / CLI / CI / End-to-End Integration
Phase 9 Final Audit
```

There is **no implementation Phase 1**. Step 1 is the freeze. Numbering then follows the agreed list (Foundation = Phase 2).

**Platform ownership (APPROVED):** controller, CLI, CI, engine, replay, provenance, ledger, logger, ethics, and gateway are platform infrastructure. Student 4 may use them; Student 4 does not own them. Student 4 research code is evaluation (`modules/evaluation/**`).

---

## Mapping of responsibilities (normative)

| Phase | Implement | Do not implement |
|---|---|---|
| Step 1 | Architecture/contract docs only | Any production source |
| 2 | `core.config`, `core.schemas`, `core.protocols`, `environments/base.py` protocol, default YAML, contract tests for shapes | Ledger, logger, gateway, engine, adapters, students, controller, CLI |
| 3 | ledger, logger, ethics gate, gateway/cost | Adapters, engine, students, controller |
| 4 | topologies, grid/graph adapters, mock_env | Engine, students, controller |
| 5 | `core.engine` 9-phase loop; tests via **test doubles** | Controller, CLI, CI, student production modules, eval, replay |
| 6 | memory / planning / observer production modules | Controller, CLI, eval, replay, golden dataset |
| 7 | `macro_eval`, replay engine, golden dataset, scientific regression tests | Controller, CLI, CI |
| 8 | controller, CLI, CI, E2E wiring, double-run smoke, README, lockfile | New scientific features |
| 9 | import-graph audit, freeze compliance, bugfixes only | New features |

**Controller, CLI, CI, and end-to-end integration belong to Phase 8** unless a later supervisor note records an architectural necessity otherwise. None is recorded. Engine tests in Phase 5 construct `SimulationEngine` directly.

---

## Global rules for every implementation phase

- Python 3.10+, Pydantic v2, no internal `dict[str, Any]`.
- No hollow `# TODO: implement` stubs for in-scope files.
- Do not silently change scientific requirements.
- Do not implement later-phase files “while you’re here.”
- `docs/CONTRACTS.md` is SSOT for field names. In that file, “Phase 1 contract” means **MVP schema set** (`schema_version 1.0.0`), not implementation Phase 1.
- Engine must be independently usable without the CLI at all times after Phase 5.
- CLI must never contain tick logic, RNG draws, or adapter physics.
- Controller must never become a second simulation engine.

Repository tree (unchanged target):

```
configs/
data/golden_datasets/drift_calibration_v1/
src/core/
src/modules/{memory,planning,behavior,evaluation,replay}/
src/environments/adapters/
src/utils/
tests/
runs/
.github/workflows/
pyproject.toml
README.md
run_simulation.py
```

Additional required file: `src/environments/topology.py`.  
`EthicsAuditRequiredError` lives in `ethics.py` (Phase 3). Do not add `exceptions.py` unless a later phase needs it.

---

## Phase 2 — Foundation / Contracts

**Goal:** Typed SSOT for config, schemas, and protocols. Shipped YAML validates. No runtime simulation.

### Files to create

- `pyproject.toml` — `pydantic>=2.0`, `structlog`, `pyyaml`, `numpy`, `pytest`, `pytest-asyncio`; optional dev: `ruff`, `mypy`, `types-PyYAML`. Do **not** list `asyncio`. src-layout.
- `src/core/__init__.py`
- `src/core/config.py` — all config/manifest models + YAML loaders
- `src/core/schemas.py` — frozen runtime models; module docstring with the causal chain; **do not** describe `max_ticks` as tick duration
- `src/core/protocols.py` — `MemoryEngine`, `PolicyEngine`, `BehaviorObserver`, `TopologyEngine`, `MetricsEmitter`; document `propose_batch` as not implemented
- `src/environments/__init__.py`
- `src/environments/base.py` — `EnvironmentAdapter` Protocol only
- `src/modules/__init__.py` and empty `__init__.py` for `memory`, `planning`, `behavior`, `evaluation`, `replay`
- `src/utils/__init__.py`
- `configs/default_simulation.yaml`
- `configs/default_experiment.yaml` — comment that default topology is `complete`
- `tests/__init__.py`
- `tests/test_contracts.py` — YAML loaders; union discriminators; `ExecutedAction` type; `FailureReason` names; `schema_version` defaults

### Files to modify

- None (greenfield).

### Dependencies

- PyPI packages only.

### Tests

- Default YAMLs parse.
- Unknown `action_type` / ninth world event rejected.
- `ActionResult.executed_action` cannot be a string.
- `tick` is an index; no `dt` field exists on configs or schemas.

### Acceptance criteria

- Contract tests pass for this subset.
- Zero engine/gateway/adapter/CLI code.

### Must NOT implement yet

- `ledger.py`, `logger.py`, `ethics.py`, `gateway.py`, `engine.py`, `controller.py`
- Concrete adapters, student algorithms, replay, evaluation, CI, `run_simulation.py`

**Default YAML values:** `max_ticks: 10`, `max_concurrency: 4`, `timeout_seconds: 5.0`, `taxonomy_version: phase1-closed-v1`, `execution_mode: measurement`, `run_profile: smoke`; experiment: `experiment_id: default_smoke`, `memory_type: fifo`, `policy_type: mock_llm`, `topology: complete`, `population_size: 5`, `run_seeds: [42]`, `model_id: mock-llm-v1`, `prompt_version: v1`, `embedding_model_id: mock-emb-v1`, `embedding_dimensions: 8`.

---

## Phase 3 — Infrastructure

**Goal:** Ledger, structured logger, ethics gate, LLM gateway + cost gate. No 9-phase engine.

### Files to create

- `src/core/ledger.py`
- `src/utils/logger.py`
- `src/core/ethics.py`
- `src/core/gateway.py`

### Files to modify

- `tests/test_contracts.py` — ledger purity (two `ExperimentConfig`s, same `run_seed`, identical parent stream seeds)
- `src/core/__init__.py`

### Dependencies

- Phase 2 contracts.

### Tests

- Stream derivation ignores condition parameters.
- Unknown stream name raises.
- Four parent streams plus documented child-name API if implemented as `derive(run_seed, name)` for registered names.
- Ethics gate check function (controller enforcement is Phase 8).
- Unknown `model_id` fails loudly; measurement mode never cache-hits; CostGate dry-run returns `float`.

### Acceptance criteria

- No `random.random()` inside seed derivation.
- Logger `sequence_no` is per-key, including under concurrent tasks.
- Ethics module docstring: procedural safeguard, not a bias detector.

### Must NOT implement yet

- Engine, controller, adapters, student modules, CLI, evaluation, replay
- Writing `run_manifest.json` (controller, Phase 8)

---

## Phase 4 — Environment / Topology

**Goal:** Four real topology families, two adapters, mock grid world. Engine still absent.

### Files to create

- `src/environments/topology.py`
- `src/environments/adapters/__init__.py`
- `src/environments/adapters/grid_adapter.py`
- `src/environments/adapters/graph_adapter.py`
- `src/environments/mock_env.py`
- `tests/test_environment.py`

### Files to modify

- `tests/test_contracts.py` — graph non-adjacent move → `ENVIRONMENT_REJECTION`; `(node_id, 0)` encoding
- `src/environments/__init__.py`

### Dependencies

- Phases 2–3. Topology randomness uses `agent_initialization_rng` **only for edge sampling**, never for default placement.

### Tests

- Each topology: undirected, sorted neighbors, deterministic given the same initialization stream.
- Grid 4-connected, no wrap; OOB/diagonal → `ENVIRONMENT_REJECTION`.
- Default placement is deterministic and **does not** consume RNG.
- Changing topology family does not require consuming `environment_rng`.
- Occupancy: sequential apply, later mover `EXECUTION_CONFLICT`.

### Acceptance criteria

- No empty topology stubs.
- Adapters import neither cognition nor engine nor gateway.

### Must NOT implement yet

- `engine.py`, student modules, controller, CLI, evaluation, replay

---

## Phase 5 — Simulation Engine

**Goal:** Cognition-blind 9-phase loop, independently usable **without** controller or CLI.

Callers (tests) supply: `run_id`, output directory, `SimulationConfig`, ledger streams, logger, `EnvironmentAdapter`, `MemoryEngine`, `PolicyEngine`, `BehaviorObserver`, `MetricsEmitter`.

The engine writes `events.jsonl` and `behavior.jsonl` into the provided directory. It does **not** write manifests, `evaluation.json`, or `cost_logs.csv`. It does **not** load YAML or consult ethics.

### Files to create

- `src/core/engine.py`
- `tests/test_engine.py` — phase order, stalled-policy fallback, deterministic execution order
- `tests/doubles.py` — test-only protocol doubles (not production modules)

### Files to modify

- `tests/test_contracts.py` — adapter decoupling using doubles + both real adapters
- `src/core/__init__.py`

### Dependencies

- Phases 2–4.

### Tests

- Engine constructed and `run()` without `controller.py` or `run_simulation.py` existing.
- Phase order 1→9 in logs.
- Stalled / hung propose → `LLM_TIMEOUT`, `action_origin="fallback"`, **chain continues** without draining the sync worker (Option A). Capacity wait is inside `timeout_seconds`; timed-out running calls keep their concurrency slot until they return; late proposals are discarded.
- Identical `run_seed` → identical phase-5 agent order.
- Engine does not import concrete adapters or student packages.

### Acceptance criteria

- Engine is a library. Tests are the composition root until Phase 8.
- Snapshots written by the engine, not by the observer double.

### Must NOT implement yet

- `controller.py`, `run_simulation.py`, CI, production student modules, `macro_eval.py`, `replay_engine.py`

**Architectural necessity check (controller in this phase):** none. Tests substitute for the composition root.

---

## Phase 6 — Student Modules

**Goal:** Production Memory, Planning, Observer implementations.

### Files to create

- `src/modules/memory/mock_memory.py` — `NullMemoryEngine`, `FifoMemoryEngine`, `MockVectorMemoryEngine` (complete deterministic stand-in)
- `src/modules/planning/mock_policy.py` — `MockLLMPolicy`, `Level0BaselinePolicy` (no gateway)
- `src/modules/behavior/observer.py`
- `tests/test_modules.py`

### Files to modify

- module `__init__.py` exports
- `tests/test_contracts.py` / `tests/test_engine.py` — may switch some cases from doubles to production mocks **in tests**, not via a controller

### Dependencies

- Phases 2–5. `MockLLMPolicy` may use gateway. Observer: schemas only.

### Tests

- Fifo bound; null empty retrieve; vector engine deterministic.
- Level 0 must not import gateway.
- Observer AST has no `open()` / Path writes; fallback snapshots `included_in_drift_calculation is False`.

### Acceptance criteria

- A test can wire engine + production modules without `controller.py`.

### Must NOT implement yet

- `golden_dataset_generator.py`, `macro_eval.py`, `replay_engine.py`, controller, CLI, CI

---

## Phase 7 — Evaluation / Replay / Scientific Regression

**Goal:** Run-level evaluation, replay (reconstruction + deterministic execution replay), golden dataset, scientific regression. Still no CLI/controller.

Tests invoke `macro_eval` and `replay_engine` directly against run directories produced by Phase 5–6 engine tests.

### Files to create

- `src/modules/evaluation/macro_eval.py`
- `src/modules/replay/replay_engine.py`
- `src/modules/behavior/golden_dataset_generator.py`
- `data/golden_datasets/drift_calibration_v1/trajectories.jsonl`
- `data/golden_datasets/drift_calibration_v1/manifest.json`
- `tests/test_evaluation.py`
- `tests/test_replay.py`
- `tests/test_scientific_regression.py`

### Files to modify

- `src/core/engine.py` only if a **replay-safe** API is required (e.g. `run_execution_replay(...)` that does not call `plan_actions`). Do not add controller hooks.
- `src/modules/behavior/observer.py` only if a pure trajectory scorer is required for golden tests.

### Dependencies

- Phases 2–6.

### Tests

- `evaluation.json` run-level scalars; `per_agent` nested; `compute_matched_seed_contrasts` exact keys.
- Reconstruction replay: timeline from `events.jsonl` matches original proposals/perceptions.
- Execution replay: uses **logged execution order and pre-tick snapshots**; does not re-plan; does not call gateway; does not overwrite original artifacts; writes `runs/<run>/replay/`.
- Scientific regression: (a) no_drift / known_synthetic_drift labeled correctly; (b) confounded_drift not flagged as genuine; (c) cooperation rate within tolerance — **not** bit-for-bit JSONL equality.
- Replay tests must **not** assert live-LLM reproducibility.

### Acceptance criteria

- Evaluation is not in the tick loop.
- Replay overclaim check: tests document what is allowed to differ (`duration_ms`, UTC stamps, new sequence_no in replay files).

### Must NOT implement yet

- `controller.py`, `run_simulation.py`, CI workflow, README E2E instructions that assume a CLI

---

## Phase 8 — Controller / CLI / CI / End-to-End Integration

**Goal:** Composition root, user entry, CI, full artifact set including manifests.

### Files to create

- `src/core/controller.py` — load configs, ethics enforcement, run directory, manifests, wire concretes, `engine.run()` per seed, invoke `macro_eval` after the final tick’s `emit_metrics()`. **No tick-phase implementations.**
- `run_simulation.py` — argparse/YAML paths; calls controller; **no** adapter physics, **no** RNG, **no** 9-phase logic
- `.github/workflows/ci.yml` — full pytest on every push, including double-run MockLLM and scientific regression
- `README.md`
- lockfile (`uv.lock` or `poetry.lock`) preferred so `lockfile_sha256` is real
- optional `runs/.gitkeep`

### Files to modify

- `tests/test_contracts.py` — double-run determinism smoke (exclude timestamps, git SHA, `run_id` timestamp portion, `duration_ms`, cost latencies)
- `pyproject.toml` — optional script entry
- tests that previously built engines manually may add controller-level E2E cases **in addition**, not as a replacement for engine unit tests

### Dependencies

- Phases 2–7.

### Tests

- `python run_simulation.py` produces a complete run directory.
- Engine unit tests still pass without invoking the CLI.
- Population warning if `run_profile=experiment` and `N ∉ [10, 30]`.
- Ethics refusal path at controller (not inside engine).
- CI workflow present and invokes pytest.

### Acceptance criteria

- Controller is wiring + provenance + lifecycle, not a second engine.
- CLI is a thin client of the controller.
- Smoke default: 10 ticks, 5 agents (not the scientific MVP N).

### Must NOT implement yet

- Open taxonomies, semantic cache, extra RNG streams, new scientific metrics

---

## Phase 9 — Final Audit

**Goal:** Prove the freeze was honored. No features.

### Files to create

- `tests/test_import_graph.py` — forbidden import matrix

### Files to modify

- Bugfixes only. `docs/` addendum only if a new genuine contradiction appears.

### Audit checklist

- [ ] Engine cognition-blind and environment-agnostic
- [ ] Engine usable without CLI/controller
- [ ] CLI has no simulation logic
- [ ] Controller contains no 9-phase implementation
- [ ] Policy/memory have no environment access
- [ ] Observer has no gateway and no I/O
- [ ] Evaluation not in tick path
- [ ] Replay does not invoke planning or gateway
- [ ] Replay does not claim live-provider bit-for-bit reproduction
- [ ] Artifact writers unique
- [ ] Ledger purity; topology does not consume environment/placement default draws
- [ ] Default placement RNG-free
- [ ] No `dt` / no simulated continuous time
- [ ] Graph movement semantics
- [ ] Fallback excluded from drift
- [ ] Ethics gate at controller
- [ ] Measurement mode: no cache hits
- [ ] Closed unions
- [ ] Double-run determinism ≠ scientific regression
- [ ] Four topology families are real
- [ ] Student 4 research code is evaluation, not kernel
- [ ] No `dict[str, Any]` on internal flow
- [ ] No `# TODO: implement`

### Must NOT implement yet

- Post-MVP registries, live paid providers, UI, distributed engine

---

## Implementation dependency order

```
Step 1  docs freeze
  → Phase 2  contracts
    → Phase 3  infrastructure
      → Phase 4  environment / topology
        → Phase 5  simulation engine (test doubles as composition root)
          → Phase 6  student modules
            → Phase 7  evaluation / replay / scientific regression
              → Phase 8  controller / CLI / CI / E2E
                → Phase 9  audit
```

---

## Exact file assignment by phase

### Step 1 (already done; docs only)

`docs/ARCHITECTURE.md`, `CONTRACTS.md`, `DATA_FLOW.md`, `MODULE_DEPENDENCIES.md`, `ARTIFACT_OWNERSHIP.md`, `IMPLEMENTATION_PLAN.md`, `FREEZE_MATRIX.md`

### Phase 2

Create: `pyproject.toml`, `src/core/{__init__,config,schemas,protocols}.py`, `src/environments/{__init__,base}.py`, `src/modules/__init__.py`, `src/modules/{memory,planning,behavior,evaluation,replay}/__init__.py`, `src/utils/__init__.py`, `configs/default_simulation.yaml`, `configs/default_experiment.yaml`, `tests/__init__.py`, `tests/test_contracts.py` (shape tests).

### Phase 3

Create: `src/core/{ledger,ethics,gateway}.py`, `src/utils/logger.py`.  
Modify: `tests/test_contracts.py`, `src/core/__init__.py`.

### Phase 4

Create: `src/environments/topology.py`, `src/environments/adapters/{__init__,grid_adapter,graph_adapter}.py`, `src/environments/mock_env.py`, `tests/test_environment.py`.  
Modify: `tests/test_contracts.py`, `src/environments/__init__.py`.

### Phase 5

Create: `src/core/engine.py`, `tests/test_engine.py`, `tests/doubles.py`.  
Modify: `tests/test_contracts.py` (decoupling), `src/core/__init__.py`.  
**Do not create `controller.py`.**

### Phase 6

Create: `src/modules/memory/mock_memory.py`, `src/modules/planning/mock_policy.py`, `src/modules/behavior/observer.py`, `tests/test_modules.py`.  
Modify: module `__init__.py`, engine/module tests.

### Phase 7

Create: `src/modules/evaluation/macro_eval.py`, `src/modules/replay/replay_engine.py`, `src/modules/behavior/golden_dataset_generator.py`, `data/golden_datasets/drift_calibration_v1/*`, `tests/test_evaluation.py`, `tests/test_replay.py`, `tests/test_scientific_regression.py`.  
Modify: `engine.py` only for a replay-safe non-planning API if needed.

### Phase 8

Create: `src/core/controller.py`, `run_simulation.py`, `.github/workflows/ci.yml`, `README.md`, lockfile, optional `runs/.gitkeep`.  
Modify: `tests/test_contracts.py` (double-run smoke), `pyproject.toml` if needed.

### Phase 9

Create: `tests/test_import_graph.py`.  
Modify: bugfix-only.

---

## Explicitly out of scope until after Phase 9

- Runtime action/event registries
- Semantic cache
- `propose_batch`
- Activating `conflict_resolution_rng` for occupancy
- Live provider SDKs beyond registry failure
- Extra parent RNG streams
- Continuous simulated time / `dt`
- Randomized placement unless supervisor-approved
