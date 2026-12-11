# 03 — Repository Tour

After this chapter you should be able to open the repo and know **where to look**.

Package layout uses **src-layout**: importable code lives under `src/`. Tests live under `tests/`. The CLI entry script lives at the repo root.

---

## Top-level tree (important parts)

```text
code/
├── run_simulation.py          # CLI entry (thin)
├── pyproject.toml             # package metadata, pytest/mypy/ruff
├── README.md
├── configs/
│   ├── default_simulation.yaml
│   └── default_experiment.yaml
├── docs/                      # freeze docs + this student_guide/
├── data/golden_datasets/      # synthetic drift calibration
├── runs/                      # created at runtime (not source)
├── src/
│   ├── core/                  # platform kernel + infra contracts
│   ├── environments/          # world adapters + topology
│   ├── modules/               # student + post-hoc modules
│   └── utils/                 # logger helpers
└── tests/                     # pytest suite + doubles
```

---

## `configs/`

**Purpose:** Human-authored YAML defaults for smoke runs.

**Belongs here:** Valid `SimulationConfig` / `ExperimentConfig` YAML.

**Does not belong here:** Runtime outputs, Python logic, secrets.

| File | Loads into |
|------|------------|
| `default_simulation.yaml` | `SimulationConfig` (10 ticks, concurrency 4, measurement, smoke) |
| `default_experiment.yaml` | `ExperimentConfig` (5 agents, fifo, mock_llm, complete, seed 42) |

Loaders: `load_simulation_config` / `load_experiment_config` in `src/core/config.py`.

---

## `docs/`

**Purpose:** Authoritative architecture freeze + this student guide.

Read freeze docs when making contract-sensitive decisions. Read `student_guide/` for teaching.

---

## `src/core/` — platform contracts and kernel

| File | Responsibility | Important public API | Usually called by |
|------|----------------|----------------------|-------------------|
| `constants.py` | Single `SCHEMA_VERSION = "1.0.0"` | `SCHEMA_VERSION` | config + schemas |
| `schemas.py` | Frozen runtime models, enums, unions | `AgentState`, actions, `ActionResult`, logs, etc. | nearly everything |
| `config.py` | Frozen configs + YAML loaders + manifests | `SimulationConfig`, `ExperimentConfig`, loaders | CLI, controller, tests |
| `protocols.py` | Cognition/topology/metrics Protocols | `MemoryEngine`, `PolicyEngine`, … | engine type hints, modules |
| `ledger.py` | Pure RNG stream derivation | `derive`, `derive_all`, `derive_stream_seed` | controller, tests, gateway seed |
| `logger` is under `utils/` | — | — | — |
| `ethics.py` | Procedural demographics audit gate | `EthicsAuditGate` | controller |
| `gateway.py` | LLM door + CostGate + MockLLM | `LLMGateway`, `MockLLMProvider`, `CostGate` | controller, MockLLMPolicy |
| `engine.py` | 9-phase tick kernel | `SimulationEngine`, `JsonlMetricsEmitter` | controller, replay, tests |
| `controller.py` | Composition root | `ExperimentController` | `run_simulation.py`, tests |
| `__init__.py` | Package exports | re-exports | importers |

**Import rules (summary):**

- `schemas` / `config` / `protocols` must stay low-level.
- `engine` may type-hint `EnvironmentAdapter` but must not import concrete adapters or student concretes.
- `controller` may import concretes (it is the composition root).

> **DO NOT MODIFY WITHOUT SUPERVISOR / CONTRACT CHANGE**  
> Especially `schemas.py`, `engine.py` phase order, `ledger.py` derivation, gateway measurement rules.

---

## `src/utils/`

| File | Responsibility |
|------|----------------|
| `logger.py` | `SimulationLogger`, causal trace IDs, sequence allocation, behavior JSONL write helper used by engine |
| `__init__.py` | Re-exports |

**Belongs here:** Cross-cutting logging utilities.

**Does not belong here:** Planning logic, evaluation math.

---

## `src/environments/`

| Path | Responsibility |
|------|----------------|
| `base.py` | Authoritative `EnvironmentAdapter` Protocol |
| `topology.py` | `CompleteGraphTopology`, `RingLatticeTopology`, `ErdosRenyiTopology`, `SmallWorldTopology`, `TOPOLOGY_BY_NAME` |
| `mock_env.py` | `MockEnvironment` (grid-backed convenience) |
| `adapters/grid_adapter.py` | `GridWorldAdapter` |
| `adapters/graph_adapter.py` | `GraphWorldAdapter` |
| `adapters/_shared.py` | Shared accept/reject/result helpers |
| `adapters/__init__.py` | Exports adapters |
| `__init__.py` | Package exports |

**Belongs here:** World physics and topology structure.

**Does not belong here:** Memory, policy, gateway, evaluation.

**Who calls it:** Controller (graph + topology), engine (via Protocol), environment tests.

---

## `src/modules/` — research and post-hoc tools

### `modules/memory/`

| File | Classes |
|------|---------|
| `mock_memory.py` | `NullMemoryEngine`, `FifoMemoryEngine`, `MockVectorMemoryEngine` |

> **SAFE TO MODIFY AS A STUDENT** (Student 1): add new `MemoryEngine` implementations here.

Forbidden: importing environments or gateway.

### `modules/planning/`

| File | Classes |
|------|---------|
| `mock_policy.py` | `MockLLMPolicy`, `Level0BaselinePolicy`, `LLMGatewayPort`, `LEVEL0_CANDIDATE_SET_SIZE` |

> **SAFE TO MODIFY AS A STUDENT** (Student 2): add new `PolicyEngine` implementations here.

Forbidden: importing environments; mutating `AgentState`; Level-0 must stay gateway-free if it is Level-0.

### `modules/behavior/`

| File | Responsibility |
|------|----------------|
| `observer.py` | `DefaultBehaviorObserver`, trajectory helpers, thresholds |
| `golden_dataset_generator.py` | Writes synthetic golden trajectories under `data/golden_datasets/` only |

> **SAFE TO MODIFY AS A STUDENT** (Student 3): observer research behind `BehaviorObserver`.

Forbidden in observer: file I/O, gateway, state mutation.

### `modules/evaluation/`

| File | Responsibility |
|------|----------------|
| `macro_eval.py` | Sole writer of `evaluation.json`; matched-seed contrasts |

> **SAFE TO MODIFY AS A STUDENT** (Student 4 research): evaluation methodology here.

Forbidden: calling live `propose`, mutating adapters, writing `events.jsonl`.

### `modules/replay/`

| File | Responsibility |
|------|----------------|
| `replay_engine.py` | Reconstruction + execution replay under `replay/` |

Platform capability (not default Student 4 homework ownership).

---

## Root CLI: `run_simulation.py`

**Responsibility:** Parse argv, load YAML via controller, print run dirs, set exit codes.

**May call:** `ExperimentController`, config paths.

**Must not call:** Engine, adapters, ledger draws, student modules, evaluation internals.

Exit codes:

- `0` success
- `2` ethics refusal
- `1` other failure

---

## `tests/`

| File | Focus |
|------|-------|
| `doubles.py` | Fake adapter/memory/policy/observer/metrics |
| `test_contracts.py` | Schemas, configs, ledger purity, determinism smoke |
| `test_infrastructure.py` | Logger, ethics, gateway, CostGate |
| `test_environment.py` | Topology + adapters |
| `test_engine.py` | 9 phases, Option A timeouts, concurrency |
| `test_modules.py` | Memory/policy/observer production modules |
| `test_evaluation.py` | macro_eval |
| `test_replay.py` | reconstruction / execution replay |
| `test_scientific_regression.py` | golden drift calibration |
| `test_controller.py` | controller/CLI boundaries |
| `test_import_graph.py` | forbidden import AST guards |

---

## Runtime: `runs/`

Created when you execute simulations. Each seed gets:

`runs/<YYYYMMDDTHHMMSSZ>_<experiment_id>/`

Typical files: manifests, `events.jsonl`, `behavior.jsonl`, `evaluation.json`, optional `cost_logs.csv`, optional `ethics_audit.json`, optional `replay/`.

Do not commit scientific conclusions that depend on untracked volatile timestamps without reading manifests carefully.

---

## `data/golden_datasets/`

Synthetic labeled trajectories for drift-classifier regression. Generated by `golden_dataset_generator.py`. Not live simulation output.

---

## How to navigate day-to-day

| Question | Open first |
|----------|------------|
| What fields does `ActionResult` have? | `src/core/schemas.py` |
| How is a tick scheduled? | `src/core/engine.py` |
| How do I wire a full experiment? | `src/core/controller.py` |
| Where is FIFO memory? | `src/modules/memory/mock_memory.py` |
| Who writes `evaluation.json`? | `src/modules/evaluation/macro_eval.py` |
| Why can’t I import gateway in observer? | `docs/MODULE_DEPENDENCIES.md` + this guide ch. 02 |

Next: [04_CONFIG_AND_SCHEMAS.md](04_CONFIG_AND_SCHEMAS.md).
