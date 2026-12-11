# Module Dependencies

**Status:** **STEP 1 = APPROVED** — authoritative baseline (2026-09-09). Arrows below are the only allowed compile/import dependencies for library code. Controller composition at the process edge may construct concretes; the engine must not import them. Platform infrastructure is owned by the platform, not Student 4.

---

## 1. Package map

| Package | Path | Allowed to import |
|---|---|---|
| `core.config` | `src/core/config.py` | pydantic, stdlib. **MVP decision:** config does **not** import schemas. Manifests live in config. |
| `core.schemas` | `src/core/schemas.py` | pydantic, stdlib, enum |
| `core.protocols` | `src/core/protocols.py` | `core.schemas` |
| `environments.base` | `src/environments/base.py` | `core.schemas`, `core.protocols` (`TopologyEngine` only if needed for type hints). Adapter protocol may live here without importing adapters. |
| `core.ledger` | `src/core/ledger.py` | stdlib hashlib / random |
| `utils.logger` | `src/utils/logger.py` | structlog, `core.config.LoggingConfig`, `core.schemas` (`EngineLogRecord`, `BehavioralSnapshot`) |
| `core.gateway` | `src/core/gateway.py` | `core.config`, `core.schemas` (LLM + cost rows), `core.ledger` (mock stream), logger |
| `core.ethics` | `src/core/ethics.py` | `core.config.ExperimentConfig`, `core.schemas.EthicsAuditRecord`, stdlib json/path |
| `environments.topology` | `src/environments/topology.py` | `core.protocols.TopologyEngine`, `core.config.TopologyParams`, stdlib |
| `environments.adapters` | `src/environments/adapters/*.py` | `environments.base`, `core.schemas`, `core.protocols.TopologyEngine` |
| `environments.mock_env` | `src/environments/mock_env.py` | `environments.adapters.grid_adapter` |
| `core.engine` | `src/core/engine.py` | `core.schemas`, `core.protocols`, `environments.base.EnvironmentAdapter`, `core.config.SimulationConfig`, `core.ledger`, `utils.logger` |
| `modules.memory` | `src/modules/memory/` | `core.schemas`, `core.protocols` |
| `modules.planning` | `src/modules/planning/` | `core.schemas`, `core.protocols`, `core.gateway` (MockLLMPolicy only) |
| `modules.behavior.observer` | `src/modules/behavior/observer.py` | `core.schemas`, `core.protocols` |
| `modules.behavior.golden_dataset_generator` | `src/modules/behavior/golden_dataset_generator.py` | `core.schemas`, stdlib, pathlib — may write **only** under `data/golden_datasets/` |
| `modules.evaluation` | `src/modules/evaluation/macro_eval.py` | `core.schemas`, `core.config` (manifests), stdlib json, pathlib |
| `modules.replay` | `src/modules/replay/replay_engine.py` | `core.schemas`, `core.protocols`, `environments.base`, `core.engine` (replay-safe API only), `utils.logger`, **not** gateway, **not** PolicyEngine implementations. **Platform** code (Phase 7), not Student 4 by default. |
| `core.controller` | `src/core/controller.py` | Composition root (Phase 8, **platform**): config, ethics, ledger, gateway, engine, concrete modules, adapters, topology, macro_eval. Must not implement tick phases. |
| `run_simulation.py` | repo root | `core.controller`, `core.config` only |

**Shared contracts live in `core.schemas`.**  
**Configuration shapes live in `core.config`.**  
Protocols import schemas; they do not redefine `MemoryContext`, `ExperienceRecord`, or `BehavioralSnapshot`.

---

## 2. Dependency matrix

Rows import columns. `C` = composition-root only (controller / CLI / tests). `Y` = allowed library import. Blank = forbidden. Tests may import anything; they are not library code. The controller does not exist until implementation Phase 8; Phase 5–7 tests play the `C` role.

|  | config | schemas | protocols | env.base | ledger | logger | gateway | ethics | topology | adapters | engine | memory | planning | observer | macro_eval | replay |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| **config** |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |
| **schemas** |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |
| **protocols** |  | Y |  |  |  |  |  |  |  |  |  |  |  |  |  |  |
| **env.base** |  | Y | Y |  |  |  |  |  |  |  |  |  |  |  |  |  |
| **ledger** |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |
| **logger** | Y | Y |  |  |  |  |  |  |  |  |  |  |  |  |  |  |
| **gateway** | Y | Y |  |  | Y | Y |  |  |  |  |  |  |  |  |  |  |
| **ethics** | Y | Y |  |  |  | Y |  |  |  |  |  |  |  |  |  |  |
| **topology** | Y |  | Y |  |  |  |  |  |  |  |  |  |  |  |  |  |
| **adapters** |  | Y | Y | Y |  |  |  |  | Y* |  |  |  |  |  |  |  |
| **engine** | Y | Y | Y | Y | Y | Y |  |  |  |  |  |  |  |  |  |  |
| **memory** |  | Y | Y |  |  |  |  |  |  |  |  |  |  |  |  |  |
| **planning** |  | Y | Y |  |  |  | Y† |  |  |  |  |  |  |  |  |  |
| **observer** |  | Y | Y |  |  |  |  |  |  |  |  |  |  |  |  |  |
| **macro_eval** | Y | Y |  |  |  |  |  |  |  |  |  |  |  |  |  |  |
| **replay** | Y | Y | Y | Y | Y | Y |  |  |  |  | Y‡ |  |  | Y§ | Y |  |
| **controller** | C | C | C | C | C | C | C | C | C | C | C | C | C | C | C | C |

\* `GraphWorldAdapter` may depend on `TopologyEngine` (protocol) and receive a topology instance. `GridWorldAdapter` must not require topology for movement.  
† Only `MockLLMPolicy` uses gateway. `Level0BaselinePolicy` must not import gateway. Prefer injecting the gateway as a constructor argument typed as a narrow protocol defined in `core.protocols` or `core.gateway`, so planning does not import provider internals.  
‡ Replay may call an engine **replay-safe** API that excludes `plan_actions` and does not redraw `environment_rng`. It uses logged `execution_order` + `state_snapshot`. It must not call `propose`.  
§ Replay constructs/uses a `BehaviorObserver` instance for observation; it does not import observer I/O (there is none).

---

## 3. Enforced constraints (must have tests or import checks)

### 3.1 Engine depends on protocols and `EnvironmentAdapter`

`core.engine` type hints: `MemoryEngine`, `PolicyEngine`, `BehaviorObserver`, `MetricsEmitter`, `EnvironmentAdapter`.  
Constructor accepts instances. No default concrete adapter.

### 3.2 Engine must not depend on concrete grid/graph implementations

Forbidden imports in `core/engine.py`:

- `environments.adapters.grid_adapter`
- `environments.adapters.graph_adapter`
- `environments.mock_env`
- `environments.topology` (engine does not build graphs)

Zero adapter-specific `if adapter_kind == ...` branching in engine or cognition modules.

### 3.3 PolicyEngine must not directly access the environment

Forbidden in `modules/planning/**`:

- `environments` imports
- `EnvironmentAdapter` method calls
- `AgentState` mutation

Policy sees `Perception` + `MemoryContext` only.

### 3.4 MemoryEngine must not directly access the environment

Forbidden in `modules/memory/**`:

- `environments` imports
- adapter calls
- gateway imports

### 3.5 BehaviorObserver must not access the LLM gateway

Forbidden in `observer.py`:

- `core.gateway` import
- constructor parameter named gateway / llm / provider
- any HTTP or model call

### 3.6 BehaviorObserver must not perform file I/O

Forbidden in `observer.py`: `open`, `pathlib.Path.write_*`, json dump to disk, structlog file writers.  
Returning a model is allowed. The engine writes `behavior.jsonl`.

(`golden_dataset_generator.py` **may** write dataset files; it is not the live observer.)

### 3.7 Evaluation must not participate in the cognition path

`macro_eval.py` is invoked after the final tick’s `emit_metrics()`: by **tests** in Phase 7, by the **controller** in Phase 8.  
Forbidden: importing engine tick runner, calling `PolicyEngine.propose`, calling `MemoryEngine.retrieve` as part of scoring live agents, calling gateway.

It may **read** JSONL/JSON artifacts.

### 3.8 Replay must not invoke planning

Forbidden in `replay_engine.py`:

- `PolicyEngine` / `modules.planning` imports
- `core.gateway` imports
- calls to `plan_actions` / `propose`
- redrawing `environment_rng` to invent execution order

Replay uses reconstruction and/or logged-order execution replay (`ARCHITECTURE.md` §9). It is not “engine tick-phases 4–8 plus RNG.”

### 3.9 Shared contracts in `core.schemas`

Student modules must not declare parallel `MemoryContext`, `ActionProposal`, etc. Contract tests import from `core.schemas` only.

### 3.10 Configuration shapes in `core.config`

`SimulationConfig`, `ExperimentConfig`, `LoggingConfig`, `CostBudgetConfig`, `RunManifest`, `ExperimentManifest` are not duplicated in YAML-loading helpers as untyped dicts and are not redefined in `schemas.py`.

---

## 4. Direction diagram

```
            core.config
                 │
                 ▼
            core.schemas
                 │
                 ▼
            core.protocols
                 │
     ┌───────────┼────────────┐
     ▼           ▼            ▼
  ledger      logger      env.base
     │           │            │
     ▼           ▼            ▼
  gateway     ethics     topology
                              │
                              ▼
                         adapters / mock_env
                              │
     memory     planning      │      observer
        │           │         │         │
        └───────────┴────► engine ◄─────┘
                          (protocols only)
                              │
         tests (Ph 5–7) / controller (Ph 8, platform)
                              │
                    ┌─────────┴─────────┐
                    ▼                   ▼
               macro_eval            replay
              (Student 4)     (platform; no planning)
```

---

## 5. Student independence rules

| Student | Scientific / software ownership | Must not own |
|---|---|---|
| 1 Memory | `modules/memory/**` | schemas field names, engine, environment, gateway |
| 2 Planning | `modules/planning/**` implementing `PolicyEngine` | adapters, observer, evaluation, engine internals. **Planning ≠ PolicyEngine protocol** |
| 3 Behavior | `modules/behavior/**` | gateway, observer file I/O, `evaluation.json` |
| 4 Evaluation | `modules/evaluation/**` only | **Not by default:** `engine.py`, `controller.py`, `replay/**`, ledger, logger, ethics, CLI, CI |

Students 1–3 depend **down** on L0 contracts. They do not depend on each other. Platform kernel is not Student 4 research code; Student 4 *uses* engine/replay/manifests.

Staffing note: a student may *implement* platform files under supervision. That does not transfer scientific ownership. See `ARCHITECTURE.md` §2 and `FREEZE_MATRIX.md`.

---

## 6. Test-enforced decoupling

`tests/test_contracts.py` (later phases) must include:

1. Same `PolicyEngine` + `MemoryEngine` on **both** adapters; 9 phases complete; structurally valid logs; per-adapter determinism; **no** adapter branching in engine/module source (static grep / AST).
2. Ledger purity: two `ExperimentConfig`s sharing `run_seed` produce identical stream seeds.
3. Import-graph assertions or ruff/lint custom check for forbidden imports listed in §3 (implementation Phase 9).

Engine source must remain free of concrete adapter imports even when the controller (Phase 8) is the composition root. Controller wiring is excluded from the “no concrete imports” rule.
