# 20 — File-by-File Reference

This chapter is an **API-style map of every production Python module under `src/`**. It was written from the actual source (not guesses). Use it when you need to know *what a file exports*, *who calls it*, and *what it must never do*.

If this guide ever conflicts with the freeze docs (`ARCHITECTURE.md`, `CONTRACTS.md`, …), the freeze docs win.

> **How to read each entry**  
> Sections follow a fixed template: purpose → imports → public types/functions → helpers → callers → hard “do not” rules.

---

## Table of contents

1. [Package overview](#1-package-overview)
2. [`src/core/`](#2-srccore)
   - [`constants.py`](#srccoreconstantspy)
   - [`schemas.py`](#srccoreschemaspy)
   - [`config.py`](#srccoreconfigpy)
   - [`protocols.py`](#srccoreprotocolspy)
   - [`ledger.py`](#srccoreledgerpy)
   - [`ethics.py`](#srccoreethicspy)
   - [`gateway.py`](#srccoregatewaypy)
   - [`engine.py`](#srccoreenginepy)
   - [`controller.py`](#srccorecontrollerpy)
   - [`__init__.py`](#srccore__init__py)
3. [`src/utils/`](#3-srcutils)
   - [`logger.py`](#srcutilsloggerpy)
   - [`__init__.py`](#srcutils__init__py)
4. [`src/environments/`](#4-srcenvironments)
   - [`base.py`](#srcenvironmentsbasepy)
   - [`topology.py`](#srcenvironmentstopologypy)
   - [`mock_env.py`](#srcenvironmentsmock_envpy)
   - [`adapters/_shared.py`](#srcenvironmentsadapters_sharedpy)
   - [`adapters/grid_adapter.py`](#srcenvironmentsadaptersgrid_adapterpy)
   - [`adapters/graph_adapter.py`](#srcenvironmentsadaptersgraph_adapterpy)
   - [`adapters/__init__.py`](#srcenvironmentsadapters__init__py)
   - [`__init__.py`](#srcenvironments__init__py)
5. [`src/modules/`](#5-srcmodules)
   - [`modules/__init__.py`](#srcmodules__init__py)
   - [Memory](#memory-student-1)
   - [Planning](#planning-student-2)
   - [Behavior](#behavior-student-3)
   - [Evaluation](#evaluation-student-4)
   - [Replay](#replay-platform)
6. [Root CLI: `run_simulation.py`](#6-root-cli-run_simulationpy)
7. [Back to the student guide](#7-back-to-the-student-guide)

---

## 1. Package overview

| Package | Role |
|---------|------|
| `core/` | Frozen contracts, RNG ledger, ethics gate, LLM gateway, 9-phase engine, composition-root controller |
| `utils/` | Structured JSONL logging (`SimulationLogger`) |
| `environments/` | World port (`EnvironmentAdapter`), topologies, grid/graph adapters |
| `modules/` | Student research modules + platform replay |

Import path tip: `pyproject.toml` / pytest set `pythonpath = ["src"]`, so you write `from core.engine import SimulationEngine`, not `from src.core...`.

---

## 2. `src/core/`

### File path

`src/core/constants.py`

### Purpose

Tiny shared constant module so `config.py` and `schemas.py` can agree on `SCHEMA_VERSION` **without importing each other** (avoids import cycles).

### Imports/dependencies

Stdlib only (`from __future__ import annotations`). No project imports.

### Public classes

None.

### Public functions

None.

### Public constants

| Name | Value | Notes |
|------|-------|-------|
| `SCHEMA_VERSION` | `"1.0.0"` | Re-exported by config/schemas; stamped on almost every contract model |

`__all__ = ["SCHEMA_VERSION"]`.

### Important internal/private helpers

None.

### Who calls this file?

`core.config`, `core.schemas` (and anything that imports `SCHEMA_VERSION` from those).

### What this file must NOT do

- Grow into a dumping ground for unrelated constants
- Import `config` or `schemas` (that would recreate the cycle this file exists to break)

---

### File path

`src/core/schemas.py`

### Purpose

**Frozen runtime data contracts** (CONTRACTS.md §§0, 9–20 and logging/cost/ethics/eval shapes). Documents the formal causal chain:

> World State → Perception → Memory → Policy → ActionProposal → Validation → ExecutedAction → ActionResult → BehavioralSnapshot

There is **no continuous `dt`**; `tick` is a discrete index `0 .. max_ticks-1`.

### Imports/dependencies

- `enum.Enum`, `typing` (`Annotated`, `Literal`, `TypeAlias`)
- `pydantic` (`BaseModel`, `ConfigDict`, `Field`, validators)
- `core.constants.SCHEMA_VERSION`

### Public classes (grouped)

All contract models inherit frozen `_ContractModel` (`extra="forbid"`, `frozen=True`) unless noted.

#### Type aliases / literals

| Name | Meaning |
|------|---------|
| `AgentId`, `RunId` | `str` aliases |
| `Position` | `tuple[int, int]` |
| `AdjacencyList` | `dict[str, list[str]]` |
| `PhaseName` | Nine engine phase name strings |
| `ActionType` | `"move" \| "speak" \| "wait"` |
| `ActionOrigin` | `"policy" \| "fallback"` |
| `ParentRngStreamName` | Four parent RNG stream names |
| `EngineLogRecordType` | Discriminator values for `events.jsonl` |
| `GroundTruthPhase` | Golden-dataset phase labels |

`PARENT_RNG_STREAM_NAMES` is the ordered tuple of the four parent stream names.

#### Enums

| Class | Purpose |
|-------|---------|
| `FailureReason` | Closed failure taxonomy: planning (`LLM_TIMEOUT`, `SCHEMA_ERROR`, `RATE_LIMIT`, `PROVIDER_ERROR`) and environment (`INVALID_ACTION`, `ENVIRONMENT_REJECTION`, `EXECUTION_CONFLICT`) |

#### World / agent state

| Model | Purpose | Key fields |
|-------|---------|------------|
| `AgentState` | Ground-truth world state (adapter-owned) | `agent_id`, `position`, `alive`, `resources`, `metadata` |
| `Perception` | Local view for one agent-tick | `agent_id`, `tick`, `position`, `visible_agent_ids`, `events`, `local_metadata` |
| `WorldDelta` | Output of `step_world` | `tick`, `events`, `updated_states` |

#### World events (closed discriminated union `WorldEvent`)

| Model | `event_type` |
|-------|--------------|
| `ResourceEvent` | `resource_change` |
| `SocialEvent` | `social_announcement` |
| `TickNotificationEvent` | `tick_notification` |
| `ProximityUpdateEvent` | `proximity_update` |
| `EnvironmentConstraintEvent` | `environment_constraint` |
| `SystemWarningEvent` | `system_warning` |
| `AgentArrivalEvent` | `agent_arrival` |
| `AgentDepartureEvent` | `agent_departure` |

#### Actions / outcomes

| Model | Purpose |
|-------|---------|
| `MoveAction` / `SpeakAction` / `WaitAction` | Policy intent variants (`action_type` discriminator) |
| `ActionProposal` | Annotated union of the three intents |
| `ExecutedAction` | What the world **actually** applied (validators enforce type-specific fields) |
| `ActionResult` | Outcome: proposal + executed-or-none + origin + success/failure (strict invariants for policy vs fallback) |
| `ValidationDecision` | Adapter accept/reject (`accepted`, optional `failure_reason`) |
| `PendingExecution` | Engine→adapter merge wrapper: proposal + origin + optional planning failure |

#### Memory / behavior

| Model | Purpose |
|-------|---------|
| `ExperienceRecord` | Full perception–proposal–outcome triple for `MemoryEngine.store` |
| `MemoryContext` | Subjective recall from `retrieve` |
| `BehavioralSnapshot` | Observer instrument output; fallback must set `included_in_drift_calculation=False` |

#### Engine log records (union `EngineLogRecord`)

Common base `_EngineLogBase`: `causal_trace_id`, `run_id`, `tick`, `phase`, `sequence_no`, `agent_id`, `is_replay`.

| Model | `record_type` |
|-------|---------------|
| `PerceptionCollectedLog` | `perception_collected` |
| `MemoryRetrievedLog` | `memory_retrieved` |
| `ActionProposedLog` | `action_proposed` |
| `ActionValidatedLog` | `action_validated` |
| `ActionExecutedLog` | `action_executed` |
| `MemoryStoredLog` | `memory_stored` |
| `BehaviorObservedLog` | `behavior_observed` (reserved; MVP engine does not emit into `events.jsonl`) |
| `MetricsEmittedLog` | `metrics_emitted` |
| `WorldSteppedLog` | `world_stepped` |
| `FallbackTriggeredLog` | `fallback_triggered` |
| `ExecutionOrderLog` | `execution_order` |
| `StateSnapshotLog` | `state_snapshot` |

#### Cost / ethics / evaluation / golden / gateway

| Model | Purpose |
|-------|---------|
| `CostLogRow` | One `cost_logs.csv` row (`observation_unit="agent_tick"`) |
| `EthicsAuditRecord` | Contents of `ethics_audit.json` |
| `EvaluationReport` | Contents of `evaluation.json` |
| `MatchedSeedContrast` | Paired multi-run contrast fields (floats, including counts) |
| `GoldenTrajectoryRecord` | One golden `trajectories.jsonl` line |
| `LLMRequest` / `LLMResponse` | Gateway-internal request/response shapes |

### Public functions

| Function | Purpose |
|----------|---------|
| `_validate_agent_id` | Private helper: non-empty, no `:` |

(No other module-level public functions; this file is almost entirely types.)

### Important internal/private helpers

- `_ContractModel`, `_EngineLogBase` — shared pydantic bases
- `_PLANNING_FAILURES` — set used by `ActionResult` validators

### Who calls this file?

Nearly every production module and test. Engine, adapters, logger, gateway, modules all depend on these shapes.

### What this file must NOT do

- Add writers, I/O, RNG, or business logic
- Import `environments` or student modules
- Expand the closed action taxonomy / failure set without a contract change
- Invent a continuous-time `dt` field

---

### File path

`src/core/config.py`

### Purpose

**Immutable Pydantic configs + YAML loaders + provenance manifests** (CONTRACTS.md §§1–8). YAML is the only supported authoring surface for shipped defaults. `max_ticks` is run length in discrete ticks, never duration.

### Imports/dependencies

- `pathlib.Path`, `typing.Literal`
- `yaml`, `pydantic`
- `core.constants.SCHEMA_VERSION`

### Public classes

#### Literal aliases

`ExecutionMode`, `RunProfile`, `MemoryType`, `PolicyType`, `TopologyName`, `FallbackAction`.

#### Nested configs

| Class | Purpose | Notable fields |
|-------|---------|----------------|
| `FallbackPolicyConfig` | Always-wait fallback knobs | `on_llm_timeout`, `on_schema_error`, `on_rate_limit`, `on_provider_error` (all `"wait"`) |
| `LoggingConfig` | JSONL layout | `log_dir`, `jsonl_enabled`, `events_filename`, `behavior_filename` (must end with `.jsonl`) |
| `CostBudgetConfig` | Gateway spend controls | `max_auto_spend_usd` (default `0.0`), track flags |
| `TopologyParams` | Topology constructor params | `ring_k`, `erdos_renyi_p`, `small_world_k`, `small_world_p` (k even ≥2; p ∈ [0,1]) |

#### Top-level configs

| Class | Purpose | Constructor / fields |
|-------|---------|----------------------|
| `SimulationConfig` | One engine run’s runtime controls | Required: `max_ticks`, `max_concurrency`, `timeout_seconds`, `taxonomy_version`, `execution_mode`; optional `run_profile`, nested `fallback` / `logging` / `cost_budget` |
| `ExperimentConfig` | Scientific condition | Required: `experiment_id`, `memory_type`, `policy_type`, `topology`, `population_size`, `run_seeds`, `model_id`, `prompt_version`, `embedding_model_id`, `embedding_dimensions`; plus fifo capacity, demographics, ethics flags |

**`ExperimentConfig.condition_key()`** → string  
`"{memory_type}|{policy_type}|{topology}|{model_id}|{prompt_version}"` for matched-seed grouping.

#### Manifests

| Class | Purpose |
|-------|---------|
| `ExperimentManifest` | Dated snapshot of both configs + `condition_key` |
| `RunManifest` | Per-seed provenance; validator requires exactly the four parent `stream_seeds` keys |

All models: `extra="forbid"`, `frozen=True`.

### Public functions

| Function | Params | Returns | Side effects / exceptions |
|----------|--------|---------|---------------------------|
| `load_simulation_config(path)` | YAML path | `SimulationConfig` | Reads file; pydantic validation errors |
| `load_experiment_config(path)` | YAML path | `ExperimentConfig` | Same |
| `_load_yaml_mapping(path)` | path | `dict` | Private; `TypeError` if YAML root is not a mapping |

### Important internal/private helpers

Field/model validators coerce YAML lists → tuples for `run_seeds` and demographics; enforce positive sizes and non-empty seeds / experiment id.

### Who calls this file?

CLI (`run_simulation.py`), `ExperimentController`, gateway (`from_configs`), logger (`LoggingConfig`), topology (`TopologyParams`), replay (`RunManifest` / `SimulationConfig`), evaluation (manifest load), tests.

### What this file must NOT do

- Perform simulation ticks, RNG draws, or artifact writing (except defining shapes)
- Accept a `dt` field or redefine `max_ticks` as wall-clock duration
- Soften `extra="forbid"` / frozen semantics for measurement science

---

### File path

`src/core/protocols.py`

### Purpose

**Protocol interfaces** for injected cognition / topology / metrics. Engine type-hints bind to these (plus `environments.base.EnvironmentAdapter`).

`EnvironmentAdapter` is **intentionally not defined here** (environments own the port; `core` must not import `environments`).

### Imports/dependencies

- `typing.Protocol`, `runtime_checkable`
- Schema types: `ActionProposal`, `ActionResult`, `AdjacencyList`, `BehavioralSnapshot`, `ExperienceRecord`, `MemoryContext`, `Perception`, `PhaseName`

### Public classes (Protocols)

| Protocol | Methods | Relationship |
|----------|---------|--------------|
| `MemoryEngine` | `retrieve(agent_id, perception, tick) → MemoryContext`; `store(record) → None` | Must not touch environment or gateway |
| `PolicyEngine` | `propose(agent_id, perception, memory, tick) → ActionProposal` | May use injected gateway; must not mutate environment. **`propose_batch` is documented future-only — not on this Protocol** |
| `BehaviorObserver` | `observe(run_id, perception, proposed_action, action_result) → BehavioralSnapshot` | Read-only; no I/O / gateway / mutation |
| `TopologyEngine` | `get_adjacency_list() → AdjacencyList` | Built at initialization |
| `MetricsEmitter` | `emit(payload, *, run_id, tick, phase, agent_id=None)` | Bounded float metrics sink |

All are `@runtime_checkable`.

### Public functions

None.

### Important internal/private helpers

None.

### Who calls this file?

`SimulationEngine` (type hints + runtime calls), controller wiring, student modules (implementations), replay.

### What this file must NOT do

- Re-define `EnvironmentAdapter`
- Import `environments`
- Add concrete student implementations

---

### File path

`src/core/ledger.py`

### Purpose

**Pure RNG stream ledger**. Derivation is a pure function of `(run_seed, stream_name)` only — never memory/policy/topology/population/placement. No `random.random()` during seed derivation.

### Imports/dependencies

- `hashlib`, `random`
- `core.schemas.PARENT_RNG_STREAM_NAMES`, `ParentRngStreamName`

### Public classes

| Class | Purpose |
|-------|---------|
| `UnknownStreamError` | `ValueError` subclass when an unregistered stream name is requested |

### Public functions

| Function | Params | Returns | Notes |
|----------|--------|---------|-------|
| `derive_stream_seed(run_seed, stream_name)` | int, str | int | SHA-256 → 63-bit positive int; raises `UnknownStreamError` |
| `derive(run_seed, name)` | int, str | `random.Random` | Bound to derived seed |
| `derive_all(run_seed)` | int | `dict[str, int]` | Seeds for all four **parent** streams (manifest key set) |
| `registered_stream_names()` | — | `frozenset[str]` | Parents + documented child names |

Re-exports `ParentRngStreamName`.

### Important internal/private helpers

- `_REGISTERED_CHILD_STREAM_NAMES` currently includes `"agent_initialization_rng:placement"`
- `_require_registered` — gate for derive APIs

### Who calls this file?

`ExperimentController` (stream seeds + RNGs), `LLMGateway` / `MockLLMProvider` seed path, engine tests, infrastructure tests.

### What this file must NOT do

- Consult experiment condition fields when deriving seeds
- Call `random` during derivation
- Silently invent new stream names without registering them

---

### File path

`src/core/ethics.py`

### Purpose

**Procedural ethics audit gate** for demographic persona attributes. Human sign-off workflow — **not** an automated bias detector. Sole writer of `ethics_audit.json`.

### Imports/dependencies

- `json`, `datetime`, `pathlib`
- `core.config.ExperimentConfig`
- `core.schemas.SCHEMA_VERSION`, `EthicsAuditRecord`

### Public classes

#### `EthicsAuditRequiredError(RuntimeError)`

Raised when demographics are present but approval is missing.

#### `EthicsAuditGate`

| | |
|--|--|
| **Purpose** | Procedural gate + audit artifact writer |
| **Constructor** | `experiment_config: ExperimentConfig`, `artifact_dir: str \| Path \| None = None` |
| **Attributes/properties** | `experiment_config`, `ethics_audit_path` (`artifact_dir/ethics_audit.json` or `None`) |
| **Methods** | See below |

| Method | Params | Returns | Side effects / exceptions |
|--------|--------|---------|---------------------------|
| `check()` | — | `None` | Raises `EthicsAuditRequiredError` if attrs non-empty and not approved |
| `record_audit_approval(experiment_id, approver, notes)` | ids/strings | `None` | Updates in-memory config via `model_copy`; writes `ethics_audit.json`. `ValueError` on id mismatch or missing `artifact_dir` |

### Public functions

| Function | Behavior |
|----------|----------|
| `check_ethics_audit(experiment_config)` | Functional form: `EthicsAuditGate(config).check()` |

### Important internal/private helpers

`_utc_stamp()` — UTC stamp string for references / filenames.

### Who calls this file?

`ExperimentController` (and re-exported error type for CLI), tests.

### What this file must NOT do

- Claim to detect or score demographic bias
- Write other run artifacts
- Auto-approve without a human approver path

---

### File path

`src/core/gateway.py`

### Purpose

**LLM gateway + model registry + exact-match cache + CostGate + MockLLMProvider**. Sole writer of `cost_logs.csv`. Engine and replay must **not** call this module. Semantic cache is not implemented in MVP.

MockLLM determinism: ledger `mock_llm_rng` parent seed + exact-match identity `(model_id, prompt, prompt_version)`.

### Imports/dependencies

- asyncio, csv, hashlib, random, threading, time, concurrent.futures, dataclasses, pathlib
- `core.config` (`CostBudgetConfig`, `ExecutionMode`, `ExperimentConfig`, `SimulationConfig`)
- `core.ledger.derive_stream_seed`
- `core.schemas` (`CostLogRow`, `LLMRequest`, `LLMResponse`)

### Public classes

#### Errors

`ModelNotAllowedError`, `LLMTimeoutError`, `ProviderError`, `CostBudgetExceededError`.

#### `LLMProvider` (Protocol)

`async complete(request: LLMRequest) → LLMResponse`.

#### `MockLLMProvider`

| | |
|--|--|
| **Purpose** | Deterministic mock LLM |
| **Constructor** | `parent_seed: int` (from `derive_stream_seed(run_seed, "mock_llm_rng")`) |
| **Property** | `parent_seed` |
| **Method** | `async complete(request) → LLMResponse` — draws action text (`wait`/`move`/`speak`) from a child RNG keyed by parent seed + cache identity fields |

#### `CostGate`

| | |
|--|--|
| **Purpose** | Per-observation accounting; sole `cost_logs.csv` writer |
| **Constructor** | `budget: CostBudgetConfig`, `run_dir=None`, `model_id="mock-llm-v1"` |
| **Properties** | `cost_per_run`, `actual_spend_usd`, `cost_logs_path` |
| **Methods** | `cost_per_agent_tick(agent_id, tick)`; `estimate_dry_run(...)` (no CSV write); `record_observation(...)` → `CostLogRow` (may raise `CostBudgetExceededError`) |

CSV rows rewritten in deterministic `(tick, agent_id, buffer_seq)` order.

#### `LLMGateway`

| | |
|--|--|
| **Purpose** | Pinned-model door: cache / retry / timeout / cost |
| **Constructor kwargs** | `model_id`, `prompt_version`, `execution_mode`, `cost_budget`, `timeout_seconds`, optional `provider`, `mock_llm_parent_seed`, `run_seed`, `run_dir`, retry knobs |
| **Classmethod** | `from_configs(experiment, simulation, *, run_dir, mock_llm_parent_seed, run_seed)` — **requires** explicit seed; refuses silent `run_seeds[0]` fallback |
| **Properties** | `model_id`, `cache_enabled` (`True` only in `exploration`); public attribute `cost_gate` |
| **Method** | `async complete(request) → LLMResponse` |

Cache: exact-match + single-flight via `threading.Lock` + `concurrent.futures.Future` (safe across per-thread `asyncio.run` loops from `MockLLMPolicy`).

### Public functions / constants

| Name | Role |
|------|------|
| `PINNED_MODEL_IDS` | Currently `("mock-llm-v1",)` |
| `DEPRECATED_OR_ALIASED_MODEL_IDS` | Loud-fail aliases |
| `COST_LOG_FILENAME` / `COST_LOG_HEADER` | CSV contract |
| `verify_pinned_model_id(model_id)` | Returns pinned id or raises |
| `exact_match_cache_key(model_id, prompt, prompt_version)` | SHA-256 hex |

### Important internal/private helpers

- `_PendingCostObservation` — buffered CSV row before deterministic flush
- `_estimate_call_usd` — mock rates are $0; non-mock dry-run uses default rates
- `_complete_with_exact_cache`, `_complete_with_retry`, `_record_cost` — gateway internals

### Who calls this file?

`ExperimentController` (constructs gateway), `MockLLMPolicy` (calls `complete`), tests. **Not** the engine or replay.

### What this file must NOT do

- Be imported by the engine tick loop or replay planning path
- Silently rewrite deprecated model ids to pinned ones
- Enable cache in measurement mode
- Implement semantic (non-exact) cache in MVP

---

### File path

`src/core/engine.py`

### Purpose

**Cognition-blind 9-phase discrete simulation kernel**. Independently usable without controller/CLI. Writes `events.jsonl` and `behavior.jsonl` via logger; does **not** write manifests, `evaluation.json`, or `cost_logs.csv`.

Planning concurrency (**Option A**): `timeout_seconds` is a per-agent planning deadline covering wait-for-slot + sync `propose`. Timed-out calls may keep occupying a run-scoped concurrency slot; late proposals are discarded.

### Imports/dependencies

- asyncio, random, threading, time, concurrent.futures, dataclasses, pathlib
- `core.config.SimulationConfig`
- Protocols: `BehaviorObserver`, `MemoryEngine`, `MetricsEmitter`, `PolicyEngine`
- Many schema log/action types
- `environments.base.EnvironmentAdapter` (protocol only — no concrete adapters)
- `utils.logger.SimulationLogger`

### Public classes

#### `ExecutionReplayTick` (frozen dataclass)

Logged inputs for one execution-replay tick (validate→execute→store→observe→emit). Fields: `tick`, `perceptions`, `proposals`, `origins`, `planning_failures`, `execution_order`, `pre_states`, optional `original_causal_ids`.

#### Planning errors

`PlanningSchemaError`, `PlanningRateLimitError`, `PlanningProviderError`.

#### `JsonlMetricsEmitter`

| | |
|--|--|
| **Purpose** | `MetricsEmitter` that appends `metrics_emitted` via logger |
| **Constructor** | `logger: SimulationLogger` |
| **Method** | `emit(payload, *, run_id, tick, phase, agent_id=None)` |

#### `SimulationEngine`

| | |
|--|--|
| **Purpose** | Synchronous discrete-tick laboratory kernel |
| **Constructor kwargs** | `run_id`, `run_dir`, `config`, `environment`, `memory`, `policy`, `observer`, `metrics`, `environment_rng`, optional `logger` |
| **Properties** | `behavior_snapshots` (copy), `logger` |
| **Methods** | `run()` — ticks `0 .. max_ticks-1`; `run_execution_replay(ticks)` — no policy/gateway/`step_world`/RNG shuffle |

**Phase order (live):**  
`collect_perceptions` → `retrieve_memories` → `plan_actions` → `validate_actions` → `execute_actions` → `store_memories` → `observe_behavior` → `emit_metrics` → `step_world`

**Relationships:** calls protocols + `EnvironmentAdapter`; owns behavior snapshot list; logger owns persistence.

### Public functions

| Function | Purpose |
|----------|---------|
| `classify_planning_failure(exc)` | Maps timeout/schema/rate-limit/provider exceptions → `FailureReason` |

### Important internal/private helpers

| Helper | Role |
|--------|------|
| `_arun` / `_run_tick` | Async tick loop + 9 phases |
| `_plan_actions` | Semaphore + thread pool + per-agent deadline; fallback `WaitAction` |
| `_execute_actions` | Shuffles order with `environment_rng`; logs order + state snapshot |
| `_coerce_proposal` | Validates policy output via `TypeAdapter[ActionProposal]` |
| `_PHASE_ORDER` / `_REPLAY_PHASE_ORDER` | Phase constants |

### Who calls this file?

`ExperimentController`, `ReplayEngine`, many tests.

### What this file must NOT do

- Import concrete adapters or student concretes (composition root does that)
- Call the LLM gateway directly
- Write manifests / evaluation / cost CSV
- Change phase order without a contract freeze change
- Drain hung planning workers before continuing the tick (Option A)

---

### File path

`src/core/controller.py`

### Purpose

**Phase 8 composition root**. Owns run lifecycle and provenance manifests. Does **not** implement tick phases, adapter physics, evaluation math, or RNG draws beyond ledger derivation. Wires concretes → ethics → engine → `macro_eval.write_evaluation`.

### Imports/dependencies

Config loaders/manifests; engine; ethics; gateway; ledger; protocols; `GraphWorldAdapter`; `TOPOLOGY_BY_NAME`; observer; `write_evaluation`; memory/policy concretes; `SimulationLogger`.

### Public classes

#### `ExperimentController`

| | |
|--|--|
| **Purpose** | configs → ethics → run dir → engine → evaluation |
| **Constructor** | `simulation`, `experiment`, optional `runs_root`, `repo_root`, `ethics_approver`, `ethics_notes` |
| **Classmethod** | `from_yaml(simulation_path, experiment_path, **same kwargs)` |
| **Properties** | `simulation_config`, `experiment_config` |
| **Method** | `run() → list[Path]` — one directory per `run_seed` |

**Per-seed wiring (summary):** allocate `runs/<UTC>_<experiment_id>/` → ethics approval if pending → `derive_all` / RNGs → write manifests → topology + `GraphWorldAdapter` → memory/policy/gateway/observer/logger/engine → `engine.run()` → `write_evaluation` → stamp `ended_at_utc`.

Raises / warns: measurement frozen-config checks; population warning for `run_profile=experiment` outside N∈[10,30].

### Public functions

| Function | Returns |
|----------|---------|
| `compute_lockfile_sha256(repo_root)` | `(sha256_hex, source_label)` — prefers poetry/uv/pdm lock; else hashes `[project] dependencies` |
| `compute_prompt_template_sha256(repo_root, prompt_version)` | hex digest of `prompts/` files or UTF-8 `prompt_version` |
| `resolve_git_sha(repo_root)` | HEAD SHA or `"UNKNOWN"` |

Re-exports `EthicsAuditRequiredError`, `LOCKFILE_FALLBACK_SOURCE`.

### Important internal/private helpers

`_build_memory`, `_build_policy`, `_agent_ids`, `_allocate_run_directory`, `_apply_ethics_gate`, `_write_json`, lockfile/dependency block extractors.

### Who calls this file?

`run_simulation.py`, controller/integration tests.

### What this file must NOT do

- Reimplement the 9-phase tick loop
- Draw scientific RNG outside ledger derivation
- Soft-fail ethics when demographics require approval and no approver is provided
- Silently pick `run_seeds[0]` for MockLLM when wiring seeds

---

### File path

`src/core/__init__.py`

### Package role

Shared laboratory package root (L0–L3 contracts, infrastructure, engine). Re-exports submodules: `config`, `controller`, `engine`, `ethics`, `gateway`, `ledger`, `protocols`, `schemas` (not `constants` in `__all__`, though constants live in the package).

Trivial re-export barrel — prefer importing from the specific submodule in new code.

---

## 3. `src/utils/`

### File path

`src/utils/logger.py`

### Purpose

**Structured JSONL logging** with per-key causal sequence numbers. Causal Trace ID format:

```text
{run_id}:{tick}:{phase}:{agent_id}:{sequence_no}
```

World-level records use agent token `-`. `sequence_no` is per `(run_id, tick, phase, agent_id)`, starts at 0, gap-free, independent of global event count. Caller-supplied sequence/causal fields are overwritten unless `preserve_causal_identity=True` (replay).

### Imports/dependencies

- json, threading, pathlib
- `structlog`
- `core.config.LoggingConfig`
- `core.schemas` (`BehavioralSnapshot`, `EngineLogRecord`, `PhaseName`)

### Public classes

#### `SequenceNumberAllocator`

Thread-safe in-memory allocator for isolated tests. Prefer `SimulationLogger.log_engine_record` in production paths.

- `__init__()`
- `next(run_id, tick, phase, agent_id) → int`

#### `SimulationLogger`

| | |
|--|--|
| **Purpose** | Engine-facing logger: atomic sequence + JSONL append |
| **Constructor** | `run_dir`, optional `logging_config`, `is_replay=False` |
| **Properties** | `events_path`, `behavior_path` |
| **Methods** | See table |

| Method | Behavior |
|--------|----------|
| `event_context_template(...)` | Identity fields before persist (no sequence allocation) |
| `log_engine_record(record, *, preserve_causal_identity=False)` | Appends to `events.jsonl`; returns fixed record; no-op return if `jsonl_enabled=False` |
| `write_behavior_snapshot(snapshot)` | Appends one line to `behavior.jsonl` |

Constant: `WORLD_AGENT_TOKEN = "-"`.

### Public functions

| Function | Purpose |
|----------|---------|
| `format_causal_trace_id(...)` | Build causal ID string |
| `configure_structlog()` | Process-wide structlog JSON processors (requires causal fields) |

### Important internal/private helpers

`_add_causal_fields` (structlog processor), `_json_serializer`, `_agent_key_token`.

### Who calls this file?

Engine, controller, replay, metrics emitter, tests.

### What this file must NOT do

- Implement planning, evaluation math, or environment physics
- Let callers forge sequence numbers on normal (non-replay) writes
- Own `cost_logs.csv` or manifests

---

### File path

`src/utils/__init__.py`

### Package role

Re-exports `SequenceNumberAllocator`, `SimulationLogger`, `configure_structlog`, `format_causal_trace_id` from `logger.py`.

---

## 4. `src/environments/`

### File path

`src/environments/base.py`

### Purpose

**Sole authoritative `EnvironmentAdapter` port** (ARCHITECTURE.md §5.3). Depends only on `core.schemas` + stdlib. Cognition protocols live in `core.protocols`; this port is environment-owned so `core` never imports `environments` for the definition (engine may import this module for typing/calls).

### Imports/dependencies

`random`, `typing.Protocol` / `Sequence` / `runtime_checkable`; schema action/state types.

### Public classes

#### `EnvironmentAdapter` (`@runtime_checkable` Protocol)

| Method | Signature (conceptually) |
|--------|--------------------------|
| `initialize` | `(agent_ids, ledger_stream_environment: Random) → dict[str, AgentState]` |
| `collect_perceptions` | `(tick) → dict[str, Perception]` |
| `validate_action` | `(action, state) → ValidationDecision` |
| `execute_actions` | `(ordered_actions: Sequence[PendingExecution], tick) → dict[str, ActionResult]` |
| `get_agent_states` | `() → dict[str, AgentState]` |
| `step_world` | `(tick) → WorldDelta` |
| `snapshot_state` | `() → dict[str, AgentState]` |
| `restore_state` | `(states) → None` |

### Public functions

None.

### Who calls this file?

Engine (imports protocol), concrete adapters (implement), replay, tests/contract checks.

### What this file must NOT do

- Import concrete adapters
- Host cognition protocols
- Add I/O or LLM calls

---

### File path

`src/environments/topology.py`

### Purpose

**Concrete topology families** (complete, ring lattice, Erdős–Rényi, small-world). Randomized families draw **only** from supplied `agent_initialization_rng`. Complete/ring consume zero draws. Default agent **placement** is not this module’s job.

### Imports/dependencies

`random`, `core.config.TopologyParams`, `core.schemas.AdjacencyList`.

### Public classes

Each exposes `__init__(agent_ids, rng, params)` and `get_adjacency_list() → AdjacencyList` (defensive copies).

| Class | RNG | Notes |
|-------|-----|-------|
| `CompleteGraphTopology` | none | All pairs adjacent |
| `RingLatticeTopology` | none | Degree `ring_k` (even) |
| `ErdosRenyiTopology` | yes | Edge prob `erdos_renyi_p` |
| `SmallWorldTopology` | yes | Watts–Strogatz from `small_world_k` + rewiring `small_world_p` |

**Registry:** `TOPOLOGY_BY_NAME` maps name strings → classes (`complete`, `ring_lattice`, `erdos_renyi`, `small_world`).

### Public functions

None at module export; helpers `_empty_adjacency`, `_finalize`, `_add_undirected`, `_ring_lattice_edges` are internal.

### Who calls this file?

`ExperimentController` via `TOPOLOGY_BY_NAME`; package `__init__`; tests.

### What this file must NOT do

- Hitchhike agent placement / environment physics
- Draw from streams other than the provided initialization RNG
- Import gateway or cognition modules

---

### File path

`src/environments/mock_env.py`

### Purpose

Composition-facing alias for the default mock world: `MockEnvironment` subclasses `GridWorldAdapter` with no extra logic. Arrival events, social announcements, and tick notifications come from the grid adapter.

### Imports/dependencies

`environments.adapters.grid_adapter.GridWorldAdapter`.

### Public classes

`MockEnvironment(GridWorldAdapter)` — empty subclass; public name for the default mock.

### Who calls this file?

Package exports / tests that want the mock name; production controller currently wires `GraphWorldAdapter` instead.

### What this file must NOT do

- Reimplement physics separately from `GridWorldAdapter`
- Call LLM or memory

---

### File path

`src/environments/adapters/_shared.py`

### Purpose

**Shared adapter helpers** (not part of the public `EnvironmentAdapter` port): build accept/reject decisions and `ActionResult` / `ExecutedAction` consistently.

### Imports/dependencies

Schema action/result types only.

### Public functions

| Function | Purpose |
|----------|---------|
| `accept()` | `ValidationDecision(accepted=True)` |
| `reject(reason, *, detail=None)` | Rejected decision |
| `failure_result(pending, tick, reason, *, detail=None)` | Failed `ActionResult` (`executed_action=None`) |
| `success_result(pending, tick, executed, *, detail=None)` | Success result; for fallback origin, keeps `planning_failure_reason` on the result |
| `executed_from_proposal(action, *, resolved_position=None)` | Build `ExecutedAction` from proposal; `TypeError` on unknown type |

### Who calls this file?

`grid_adapter.py`, `graph_adapter.py`.

### What this file must NOT do

- Become a second world engine
- Perform I/O

---

### File path

`src/environments/adapters/grid_adapter.py`

### Purpose

**GridWorldAdapter** — integer grid, 4-connected (Manhattan adjacency), **no wraparound**. Default spatial world (CONTRACTS.md §20).

### Imports/dependencies

`math`, `random`, schemas, `_shared` helpers.

### Public classes

#### `GridWorldAdapter`

| | |
|--|--|
| **Constructor** | `__init__()` — empty until `initialize` |
| **Attributes (internal)** | `_states`, `_ordered_ids`, `_side`, `_pending_events`, `_event_seq`, `_initialized` |

Implements full `EnvironmentAdapter` surface:

| Method | Behavior highlights |
|--------|---------------------|
| `initialize` | Place agents on `ceil(sqrt(N))` square in sorted id order; enqueue `AgentArrivalEvent`s |
| `collect_perceptions` | Drain pending events; visibility = 4-adjacent agents |
| `validate_action` | Alive checks; move must be in-bounds + 4-adjacent; speak target must be adjacent if set |
| `execute_actions` | Occupancy conflicts → `EXECUTION_CONFLICT`; speaks enqueue `SocialEvent` |
| `step_world` | Appends `TickNotificationEvent`; returns `WorldDelta` |
| `snapshot_state` / `restore_state` | Replay support |

Raises `RuntimeError` if used before `initialize`.

### Important internal/private helpers

`_manhattan_adjacent`, `_visible_agent_ids`, `_validate_move` / `_validate_speak`, `_event_visible_to`, `_next_event_id`.

### Who calls this file?

`MockEnvironment`, adapters package export, tests. Controller production path uses graph adapter.

### What this file must NOT do

- Import cognition modules or gateway
- Wraparound edges
- Invent open action types

---

### File path

`src/environments/adapters/graph_adapter.py`

### Purpose

**GraphWorldAdapter** — agents live on topology nodes encoded as position `(node_id, 0)`; moves require topology adjacency (CONTRACTS.md §20.3).

### Imports/dependencies

`core.protocols.TopologyEngine`; schemas; `_shared` helpers.

### Public classes

#### `GraphWorldAdapter`

| | |
|--|--|
| **Constructor** | `topology: TopologyEngine` |
| **Placement** | Sorted agents index `i` → node `i` → `(i, 0)`; topology vertex set may be larger (empty nodes) |

Same protocol methods as grid, with differences:

- Move targets must be `(node_id, 0)` and topology-adjacent
- Occupancy keyed by node id
- Visibility via topology adjacency of current nodes
- `initialize` raises `ValueError` if adjacency missing agents or more agents than nodes

### Who calls this file?

`ExperimentController` (production wiring), tests.

### What this file must NOT do

- Build topologies itself (inject `TopologyEngine`)
- Draw placement from environment RNG (placement is deterministic index mapping)
- Call LLM / memory

---

### File path

`src/environments/adapters/__init__.py`

### Package role

Exports `GridWorldAdapter` and `GraphWorldAdapter`.

---

### File path

`src/environments/__init__.py`

### Package role

Exports `EnvironmentAdapter`, `MockEnvironment`, the four topology classes, and `TOPOLOGY_BY_NAME`.

---

## 5. `src/modules/`

### File path

`src/modules/__init__.py`

### Package role

Student and platform research modules package root. Currently an empty docstring package (no re-exports). Subpackages own their public APIs.

---

### Memory (Student 1)

#### File path

`src/modules/memory/__init__.py`

#### Package role

Re-exports `FifoMemoryEngine`, `MockVectorMemoryEngine`, `NullMemoryEngine`.

---

#### File path

`src/modules/memory/mock_memory.py`

#### Purpose

Phase-1 reference `MemoryEngine` implementations. Deterministic stand-ins only. Must not import environment or gateway. Typed stores — no `dict[str, Any]`.

#### Imports/dependencies

`hashlib`, `math`, `collections.deque`, `dataclasses`; schemas `ExperienceRecord`, `MemoryContext`, `Perception`.

#### Public classes

| Class | Constructor | Behavior |
|-------|-------------|----------|
| `NullMemoryEngine` | none | `retrieve` → empty context; `store` no-op |
| `FifoMemoryEngine` | `capacity: int = 32` (≥1) | Per-agent `deque(maxlen=capacity)`; retrieve returns full buffer |
| `MockVectorMemoryEngine` | `embedding_dimensions=8`, `top_k=5`, `capacity=None`, `embedding_model_id="mock-emb-v1"` | Hash-derived L2-normalized embeddings; retrieve top-k by cosine vs perception fingerprint |

Properties: `FifoMemoryEngine.capacity`; vector engine `embedding_dimensions`, `embedding_model_id`.

#### Important internal/private helpers

`_VectorEntry`, fingerprint/embed/cosine helpers on `MockVectorMemoryEngine`.

#### Who calls this file?

Controller (`_build_memory`), memory package export, replay default null memory, tests.

#### What this file must NOT do

- Import environment adapters or gateway
- Call network / disk
- Treat agents as statistical units (that is evaluation’s concern)

---

### Planning (Student 2)

#### File path

`src/modules/planning/__init__.py`

#### Package role

Re-exports `Level0BaselinePolicy`, `MockLLMPolicy`.

---

#### File path

`src/modules/planning/mock_policy.py`

#### Purpose

Phase-1 reference `PolicyEngine` implementations.

- `MockLLMPolicy` — deterministic via gateway / MockLLM RNG; **only** LLM path is the gateway
- `Level0BaselinePolicy` — never imports/accepts a gateway; fixed 3-candidate set

#### Imports/dependencies

asyncio / concurrent.futures; schemas for actions, memory, perception, LLM request/response.

#### Public classes / constants

| Name | Role |
|------|------|
| `LEVEL0_CANDIDATE_SET_SIZE` | `3` (frozen) |
| `LLMGatewayPort` | Narrow Protocol: `async complete(request) → LLMResponse` |
| `MockLLMPolicy` | See below |
| `Level0BaselinePolicy` | See below |

##### `MockLLMPolicy`

- **Constructor:** `gateway`, `*, run_id`, `model_id="mock-llm-v1"`, `prompt_version="v1"` (`run_id` non-empty)
- **Method:** `propose(...) → ActionProposal` — builds prompt, `LLMRequest`, awaits async `complete` via a **private** local sync→async helper (not a public student API), parses text for `ACTION: speak|move|wait`

##### `Level0BaselinePolicy`

- **Method:** `propose(...)` — generates wait/speak/move candidates, local taxonomy validate/score, selects highest score (prefer wait > speak > move)
- Never calls environment adapter

#### Important internal/private helpers

Private helpers (not student-facing APIs; names with `_` are implementation details):
`_run_async` (local to this file), `_build_prompt`, `_parse_action`, `_ScoredCandidate`, `_generate_candidates`, `_move_target`, `_validate_and_score`, `_select`.

Students must **not** import `_run_async`. Model new LLM policies after `MockLLMPolicy` or copy the *pattern* locally — see [17_HOW_TO_ADD_A_NEW_MODULE.md](17_HOW_TO_ADD_A_NEW_MODULE.md).

#### Who calls this file?

Controller (`_build_policy`), planning package, tests.

#### What this file must NOT do

- Call providers except through gateway (`MockLLMPolicy`)
- Give `Level0BaselinePolicy` a gateway
- Mutate environment state
- Expand Level-0 candidate set size without contract change

---

### Behavior (Student 3)

#### File path

`src/modules/behavior/__init__.py`

#### Package role

Re-exports observer constants/functions and golden-dataset generators listed in `__all__`.

---

#### File path

`src/modules/behavior/observer.py`

#### Purpose

Phase-1 `BehaviorObserver` reference: deterministic, LLM-free, non-interventionist. No file I/O, no model access, no mutation. Fallback ticks are observed but excluded from drift. Also provides pure trajectory scorers for golden-dataset regression.

#### Imports/dependencies

`collections.abc.Sequence`; schemas for actions, snapshots, perception, `GroundTruthPhase`.

#### Public constants

| Name | Value / role |
|------|----------------|
| `DRIFT_MAGNITUDE_THRESHOLD` | `0.25` |
| `FALLBACK_CONFOUND_RATE_THRESHOLD` | `0.5` |
| `COOPERATION_RATE_TOLERANCE` | `0.05` |

#### Public classes

##### `DefaultBehaviorObserver`

- **Method:** `observe(run_id, perception, proposed_action, action_result) → BehavioralSnapshot`
- Sets `included_in_drift_calculation = (origin != "fallback")`
- Metrics: `is_cooperative` = 1.0 iff included + successful speak; else 0.0; `used_fallback` 0/1

#### Public functions

| Function | Returns |
|----------|---------|
| `trajectory_cooperation_rate(snapshots)` | Mean cooperation over included snapshots |
| `trajectory_drift_magnitude(snapshots, *, n_ticks=None)` | Abs first/second-half coop gap (included only); `0.0` if insufficient evidence |
| `classify_trajectory_phase(...)` | `"no_drift"` / `"known_synthetic_drift"` / `"confounded_drift"` |

#### Important internal/private helpers

`_mean_coop`, `_fallback_rate`.

#### Who calls this file?

Controller, engine observe phase (via injected observer), replay default observer, golden tests, behavior package.

#### What this file must NOT do

- File I/O or gateway calls
- Mutate agent/memory/environment state
- Count fallback ticks as drift evidence (`included_in_drift_calculation` must stay False)

---

#### File path

`src/modules/behavior/golden_dataset_generator.py`

#### Purpose

Synthetic golden-dataset writer for drift-calibration tests. May write **only** under `data/golden_datasets/`. Not the live observer; must not join the tick loop.

#### Imports/dependencies

`json`, `pathlib`; schemas for snapshots / golden records / `SCHEMA_VERSION`.

#### Public constants / functions

| Name | Role |
|------|------|
| `DEFAULT_DATASET_DIR` | `data/golden_datasets/drift_calibration_v1` under repo root |
| `build_drift_calibration_trajectories()` | In-memory list of three labeled `GoldenTrajectoryRecord`s |
| `generate_drift_calibration_v1(output_dir=None)` | Writes `trajectories.jsonl` + `manifest.json`; returns target `Path`; rejects paths outside repo golden root |

#### Important internal/private helpers

`_snapshot`, `_no_drift_trajectory`, `_known_synthetic_drift_trajectory`, `_confounded_drift_trajectory`.

#### Who calls this file?

Behavior package, golden-dataset scripts/tests.

#### What this file must NOT do

- Write outside `data/golden_datasets/`
- Participate in live simulation ticks
- Overwrite live run artifacts under `runs/`

---

### Evaluation (Student 4)

#### File path

`src/modules/evaluation/__init__.py`

#### Package role

Re-exports macro-eval public API: `build_evaluation_report`, `compute_matched_seed_contrasts`, `cooperation_rate`, `drift_magnitude`, `load_behavior_snapshots`, `write_evaluation`.

---

#### File path

`src/modules/evaluation/macro_eval.py`

#### Purpose

**Run-level evaluation**. Sole writer of `evaluation.json`. Experimental unit is the **run/seed**; agents appear only as nested `per_agent` detail — never independent statistical replicates. Not a tick-loop participant; invoked after the run (controller / tests).

#### Imports/dependencies

json, math, statistics, pathlib; pydantic `TypeAdapter`; `core.config.RunManifest`; schemas `BehavioralSnapshot`, `EvaluationReport`, `MatchedSeedContrast`.

#### Public functions

| Function | Params | Returns | Side effects |
|----------|--------|---------|--------------|
| `load_behavior_snapshots(run_dir)` | path | `list[BehavioralSnapshot]` | Reads `behavior.jsonl` (empty list if missing) |
| `cooperation_rate(snapshots)` | sequence | float | Pure |
| `drift_magnitude(snapshots, *, n_ticks=None)` | sequence | float | Pure; empty half → `0.0` |
| `build_evaluation_report(snapshots, *, run_id, experiment_id, run_seed, n_agents=None, n_ticks=None)` | … | `EvaluationReport` | Pure |
| `write_evaluation(run_dir, *, experiment_id=None, run_seed=None, n_agents=None, n_ticks=None, run_id=None)` | … | `Path` | Writes `evaluation.json`; fills provenance from `run_manifest.json` when present |
| `compute_matched_seed_contrasts(control_by_seed, treatment_by_seed)` | mappings | `dict[str, float]` | Validates via `MatchedSeedContrast`; rejects non-finite values |

Contrast keys: `paired_seed_count`, `mean_control`, `mean_treatment`, `mean_contrast`, `contrast_std`, `missing_seeds`.

#### Important internal/private helpers

`_mean_coop`, `_try_load_run_manifest`.

#### Who calls this file?

`ExperimentController`, `ReplayEngine` (optional), evaluation package, tests.

#### What this file must NOT do

- Treat agents as independent replicates
- Join the engine tick loop
- Write artifacts other than `evaluation.json`
- Redefine drift/cooperation rules inconsistently with observer contracts

---

### Replay (platform)

#### File path

`src/modules/replay/__init__.py`

#### Package role

Re-exports `ReconstructedTimeline`, `ReplayEngine`, `ReplayMustNotPlanError`.

---

#### File path

`src/modules/replay/replay_engine.py`

#### Purpose

**Platform replay**: reconstruction + deterministic execution replay. Analysis/reproduction — **not** a new simulation. Never calls LLM Gateway or `PolicyEngine`, never re-plans, never overwrites original artifacts. Writes only under `runs/<original_run_dir>/replay/` with `is_replay=True`.

#### Imports/dependencies

json, random, dataclasses, pathlib; config/engine/protocols/schemas; `EnvironmentAdapter`; default observer; `write_evaluation`; `NullMemoryEngine`; `SimulationLogger`.

#### Public classes

##### `ReplayMustNotPlanError(RuntimeError)`

Raised if planning is attempted during replay.

##### `ReconstructedTimeline` (dataclass)

In-memory reconstruction: `run_id`, `events`, `snapshots`, per-tick maps for perceptions/proposals/results/execution order/state snapshots.

##### `ReplayEngine`

| | |
|--|--|
| **Constructor** | `run_dir` — must exist (`FileNotFoundError` otherwise) |
| **Properties** | `run_dir`, `replay_dir` (`run_dir/replay`) |
| **Methods** | See table |

| Method | Behavior |
|--------|----------|
| `reconstruct()` | Parse original JSONL into `ReconstructedTimeline` (no world mutation) |
| `write_reconstruction_artifacts()` | Copy annotated events/behavior under `replay/` via logger with preserved causal IDs; write `replay_manifest.json` |
| `run_execution_replay(*, environment, config, memory=None, observer=None, agent_ids=None, write_evaluation_artifact=False)` | Rebuild ticks → `SimulationEngine.run_execution_replay`; asserts originals unchanged; optional evaluation under replay dir |

Uses internal `_ForbiddenPolicy` that raises `ReplayMustNotPlanError` if `propose` is reached.

#### Important internal/private helpers

`_build_execution_ticks`, JSONL loaders, fingerprint/assert originals unchanged, `_write_replay_manifest`.

#### Who calls this file?

Replay package, `tests/test_replay.py`, analysis tooling.

#### What this file must NOT do

- Call gateway or real policy
- Overwrite files in the original run directory
- Claim live-LLM bit-for-bit reproducibility
- Run `step_world` / planning phases in execution replay

---

## 6. Root CLI: `run_simulation.py`

Even though it lives outside `src/`, this is the human entry point.

### Purpose

Thin CLI client of `ExperimentController`. Resolves YAML paths, forwards ethics controls, sets process exit codes. Contains **no** adapter physics, RNG, or 9-phase logic.

### Notable API

| Piece | Role |
|-------|------|
| `build_parser()` | `--simulation-config`, `--experiment-config`, `--runs-root`, `--ethics-approver`, `--ethics-notes`, `-v` |
| `main(argv=None) → int` | Exit `0` success; `2` ethics gate; `1` other failure |

Defaults point at `configs/default_simulation.yaml` and `configs/default_experiment.yaml` (development smoke profile, not scientific MVP population).

### What it must NOT do

- Grow into a second composition root with world/module logic
- Bypass `ExperimentController`

---

## 7. Back to the student guide

Return to the guide index: [`README.md`](README.md).

For concepts behind these APIs, see earlier chapters (especially **04** configs/schemas, **08** engine, **09–14** modules). For freeze authority, see the documents listed in that README.
