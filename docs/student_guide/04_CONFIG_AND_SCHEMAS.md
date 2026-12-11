# 04 — Config and Schemas

This chapter teaches the **vocabulary of data** in the laboratory: what is a config, what is a schema, what is a runtime object, and what is an artifact record.

You only need basic Python. Advanced words are explained in plain language.

**Related chapters:** [03_REPOSITORY_TOUR.md](03_REPOSITORY_TOUR.md) · [05_RNG_AND_DETERMINISM.md](05_RNG_AND_DETERMINISM.md) · [06_LOGGING_AND_ARTIFACTS.md](06_LOGGING_AND_ARTIFACTS.md) · [08_SIMULATION_ENGINE.md](08_SIMULATION_ENGINE.md)

---

## Four layers you must not mix up

| Layer | What it is | Example | Lives where |
|-------|------------|---------|-------------|
| **Config** | Settings for *how to run* or *what experiment to run* | `max_ticks=10`, `memory_type="fifo"` | YAML → `SimulationConfig` / `ExperimentConfig` |
| **Schema** | Frozen Pydantic models for *scientific objects and log lines* | `Perception`, `ActionResult`, `EngineLogRecord` | `src/core/schemas.py` |
| **Runtime object** | A live Python instance used while the sim runs | an `AgentState` dict inside the adapter | Memory of a process |
| **Artifact record** | Something written to disk for later analysis | one line of `events.jsonl` | `runs/<run_id>/` |

Analogy:

- **Config** = lab protocol sheet (“run 10 ticks, 5 agents”).
- **Schema** = legal form template (“every perception must have agent_id + tick”).
- **Runtime object** = the filled form sitting on the desk during the experiment.
- **Artifact record** = the photocopy filed in the archive drawer.

```mermaid
flowchart LR
  YAML[YAML file] --> CFG[Config models]
  CFG --> CTRL[Controller wires run]
  CTRL --> RT[Runtime objects]
  RT --> SCH[Schema-typed values]
  SCH --> ART[Artifact records on disk]
```

> **DO NOT MODIFY WITHOUT SUPERVISOR / CONTRACT CHANGE**  
> `src/core/config.py`, `src/core/schemas.py`, and `SCHEMA_VERSION` are frozen contracts. Changing a field name or invariant breaks loaders, logs, evaluation, and replay.

> **SAFE TO MODIFY AS A STUDENT**  
> Your **YAML experiment settings** under `configs/` (or copies you make for local experiments), as long as they still validate. Your student modules *consume* schemas; they do not redefine them.

---

## `SCHEMA_VERSION`

```python
# src/core/constants.py
SCHEMA_VERSION = "1.0.0"
```

Both config models and schema models default `schema_version` to this constant. It is a **contract version string**, not a git commit and not a run id.

If two artifacts claim different `schema_version` values, treat them as potentially incompatible.

---

## Config models (`src/core/config.py`)

All config models are:

- **frozen** — after construction, you cannot assign fields (`model_config = frozen=True`)
- **`extra="forbid"`** — unknown YAML keys raise an error (typos fail loudly)

### Nested helpers

#### `FallbackPolicyConfig`

What to do when planning fails. In MVP every branch defaults to `"wait"`:

| Field | Default |
|-------|---------|
| `on_llm_timeout` | `"wait"` |
| `on_schema_error` | `"wait"` |
| `on_rate_limit` | `"wait"` |
| `on_provider_error` | `"wait"` |

The only legal fallback action literal today is `"wait"`. See [08_SIMULATION_ENGINE.md](08_SIMULATION_ENGINE.md) for how the engine applies this.

#### `LoggingConfig`

| Field | Default | Notes |
|-------|---------|-------|
| `log_dir` | `"runs"` | Relative run root naming convention |
| `jsonl_enabled` | `True` | If false, logger skips disk writes |
| `events_filename` | `"events.jsonl"` | Must end with `.jsonl` |
| `behavior_filename` | `"behavior.jsonl"` | Must end with `.jsonl` |

#### `CostBudgetConfig`

| Field | Default |
|-------|---------|
| `max_auto_spend_usd` | `0.0` |
| `track_cost_per_run` | `True` |
| `track_cost_per_agent_tick` | `True` |

Default max spend is **zero** — real paid LLM calls must be intentionally enabled later via gateway rules (not covered in this chapter).

#### `TopologyParams`

| Field | Default | Constraints |
|-------|---------|-------------|
| `ring_k` | `2` | even integer `>= 2` |
| `erdos_renyi_p` | `0.3` | in `[0, 1]` |
| `small_world_k` | `2` | even integer `>= 2` |
| `small_world_p` | `0.1` | in `[0, 1]` |

Details of how topologies use these: [07_ENVIRONMENTS_AND_TOPOLOGY.md](07_ENVIRONMENTS_AND_TOPOLOGY.md).

### `SimulationConfig` — how one engine run behaves

**Required fields** (no defaults):

- `max_ticks` — integer count of ticks (`>= 1`)
- `max_concurrency` — planning slot budget (`>= 1`)
- `timeout_seconds` — per-agent planning deadline (`> 0`)
- `taxonomy_version` — string pin for action/event taxonomy labeling
- `execution_mode` — `"exploration"` or `"measurement"`

**Optional / nested:**

- `run_profile` — `"smoke"` (default) or `"experiment"`
- `fallback` — `FallbackPolicyConfig`
- `logging` — `LoggingConfig`
- `cost_budget` — `CostBudgetConfig`
- `schema_version` — defaults to `SCHEMA_VERSION`

**Critical meaning of `max_ticks`:**

```text
ticks run as: 0, 1, 2, ..., max_ticks-1
```

`max_ticks` is a **count**, not a duration. There is **no** `dt` field anywhere in config or schemas.

Tiny load example:

```python
from core.config import load_simulation_config

cfg = load_simulation_config("configs/default_simulation.yaml")
print(cfg.max_ticks, cfg.execution_mode, cfg.run_profile)
# e.g. 10 measurement smoke
```

### `ExperimentConfig` — scientific condition

| Field | Meaning |
|-------|---------|
| `experiment_id` | Non-empty string id |
| `memory_type` | `"null"` \| `"fifo"` \| `"vector"` |
| `policy_type` | `"mock_llm"` \| `"level0_baseline"` |
| `topology` | `"complete"` \| `"ring_lattice"` \| `"erdos_renyi"` \| `"small_world"` |
| `topology_params` | `TopologyParams` |
| `population_size` | `>= 1` |
| `run_seeds` | Non-empty tuple of ints |
| `model_id` | Model pin string |
| `prompt_version` | Prompt pin string |
| `embedding_model_id` | Embedding model pin |
| `embedding_dimensions` | `>= 1` |
| `fifo_memory_capacity` | default `32` |
| `demographic_persona_attributes` | default empty tuple |
| `ethics_audit_approved` | default `False` |
| `ethics_audit_reference` | default `None` |

#### `condition_key()`

**Problem solved:** Group matched-seed contrasts by scientific condition without listing every seed.

**Returns:** string

```text
{memory_type}|{policy_type}|{topology}|{model_id}|{prompt_version}
```

```python
from core.config import load_experiment_config

exp = load_experiment_config("configs/default_experiment.yaml")
print(exp.condition_key())
# e.g. fifo|mock_llm|complete|mock_llm_v1|v1
```

### Manifests (provenance paperwork)

#### `ExperimentManifest`

Snapshot of both configs for an experiment directory: `experiment_id`, `created_at_utc`, nested `experiment_config` / `simulation_config`, and `condition_key`.

#### `RunManifest`

Per-seed provenance. Important rule: `stream_seeds` must contain **exactly** these four parent keys (no missing, no extras):

1. `environment_rng`
2. `conflict_resolution_rng`
3. `agent_initialization_rng`
4. `mock_llm_rng`

Also records pins such as `git_sha`, `lockfile_sha256`, model/prompt/embedding ids, concurrency, timeout, topology, memory/policy types, and `is_replay`.

Who writes manifests: the **controller**, not the engine. See [06_LOGGING_AND_ARTIFACTS.md](06_LOGGING_AND_ARTIFACTS.md) and [15_CONTROLLER_AND_CLI.md](15_CONTROLLER_AND_CLI.md).

### Loaders

```python
load_simulation_config(path) -> SimulationConfig
load_experiment_config(path) -> ExperimentConfig
```

Both:

1. Read YAML text.
2. Require the root to be a **mapping** (dict), not a list/scalar.
3. Validate into the frozen Pydantic model.

```python
# Valid idea (YAML root is a mapping)
# max_ticks: 10
# ...

# Invalid: YAML root is a list → TypeError
# - max_ticks: 10
```

---

## Literals cheat sheet

| Name | Allowed values |
|------|----------------|
| `ExecutionMode` | `exploration` \| `measurement` |
| `RunProfile` | `smoke` \| `experiment` |
| `MemoryType` | `null` \| `fifo` \| `vector` |
| `PolicyType` | `mock_llm` \| `level0_baseline` |
| `TopologyName` | `complete` \| `ring_lattice` \| `erdos_renyi` \| `small_world` |
| `ActionOrigin` | `policy` \| `fallback` |
| `PhaseName` | 9 phase names (see below) |

---

## Schema models (`src/core/schemas.py`)

Schemas are the **scientific vocabulary**. Most are frozen (`extra="forbid"`).

### World / agent state

#### `AgentState`

Ground-truth world state owned by the environment adapter.

| Field | Role |
|-------|------|
| `agent_id` | Non-empty; must not contain `:` |
| `position` | `(int, int)` |
| `alive` | default `True` |
| `resources` / `metadata` | float maps |

**Created by:** adapter `initialize` / execute / restore.  
**Consumed by:** validation, perception building, snapshots, replay restore.

#### `Perception`

Local view for one agent at one tick: `agent_id`, `tick`, `position`, `visible_agent_ids`, `events`, `local_metadata`.

**Created by:** `EnvironmentAdapter.collect_perceptions`.  
**Consumed by:** memory retrieve, policy propose, observer.

### Actions

Three proposal types form the closed union `ActionProposal`:

| Type | Key fields | Notes |
|------|------------|-------|
| `MoveAction` | `target_position` | Intent to move |
| `SpeakAction` | `content`, optional `target_agent_id` | `content` must be **non-empty** |
| `WaitAction` | `agent_id` only | Always structurally valid; used for fallback |

`ExecutedAction` is **not** the same type as a proposal. It records what the environment actually applied (`action_type`, optional move/speak fields, `resolved_position` for moves).

#### Valid / invalid examples

```python
from core.schemas import WaitAction, SpeakAction, MoveAction

# Valid wait
WaitAction(agent_id="agent_0")

# Valid speak
SpeakAction(agent_id="agent_0", content="hello")

# INVALID — empty speak content raises ValidationError
# SpeakAction(agent_id="agent_0", content="")
```

### Outcomes and validation

#### `ValidationDecision`

| Field | Rule |
|-------|------|
| `accepted` | bool |
| `failure_reason` | If rejected: only `INVALID_ACTION` or `ENVIRONMENT_REJECTION` |
| `detail` | optional string |

Accepted decisions cannot carry a failure reason.

#### `PendingExecution`

Engine→adapter wrapper: `proposed_action`, `action_origin`, optional `planning_failure_reason`.

#### `ActionResult` invariants (important)

Fields: `agent_id`, `tick`, `proposed_action`, `executed_action`, `action_origin`, `success`, optional `failure_reason` / `detail`.

**If `action_origin == "fallback"`:**

- `proposed_action` must be a `WaitAction`
- `failure_reason` must be a **planning** failure: `LLM_TIMEOUT`, `SCHEMA_ERROR`, `RATE_LIMIT`, or `PROVIDER_ERROR`
- success ⇒ `executed_action` present; failure ⇒ `executed_action` is `None`

**If `action_origin == "policy"`:**

- must **not** carry a planning failure reason
- success ⇒ `executed_action` present and `failure_reason is None`
- failure ⇒ `executed_action is None` and failure is one of `INVALID_ACTION`, `ENVIRONMENT_REJECTION`, `EXECUTION_CONFLICT`

```python
from core.schemas import ActionResult, WaitAction, FailureReason

# Valid fallback timeout outcome (conceptually)
ActionResult(
    agent_id="agent_0",
    tick=0,
    proposed_action=WaitAction(agent_id="agent_0"),
    executed_action=None,  # if success were True, this would be illegal
    action_origin="fallback",
    success=False,
    failure_reason=FailureReason.LLM_TIMEOUT,
)
```

**Created by:** environment `execute_actions` (and helpers).  
**Consumed by:** memory store, observer, evaluation readers, replay.

### Memory and behavior

| Model | Role | Creator | Consumer |
|-------|------|---------|----------|
| `ExperienceRecord` | perception + proposal + result triple | engine (builds) / memory `store` | memory engines |
| `MemoryContext` | subjective recall | `MemoryEngine.retrieve` | policy |
| `BehavioralSnapshot` | observer instrument output | `BehaviorObserver.observe` | engine writes `behavior.jsonl`; evaluation |

**Fallback drift rule:** if `action_origin == "fallback"`, then `included_in_drift_calculation` **must be** `False`.

### `FailureReason` (7 values)

| Value | Typical meaning |
|-------|-----------------|
| `LLM_TIMEOUT` | Planning deadline / timeout |
| `SCHEMA_ERROR` | Proposal failed schema validation |
| `RATE_LIMIT` | Rate limiting |
| `PROVIDER_ERROR` | Provider / gateway / budget class errors |
| `INVALID_ACTION` | Structurally wrong / mismatched action |
| `ENVIRONMENT_REJECTION` | World rules reject the action |
| `EXECUTION_CONFLICT` | Occupancy / first-arrival conflict at execute time |

### `WorldEvent` (8 types)

Discriminated by `event_type`:

1. `resource_change` → `ResourceEvent`
2. `social_announcement` → `SocialEvent`
3. `tick_notification` → `TickNotificationEvent`
4. `proximity_update` → `ProximityUpdateEvent`
5. `environment_constraint` → `EnvironmentConstraintEvent`
6. `system_warning` → `SystemWarningEvent`
7. `agent_arrival` → `AgentArrivalEvent`
8. `agent_departure` → `AgentDepartureEvent`

These are **world** events inside perceptions / `WorldDelta`, not the same thing as `EngineLogRecord` lines.

### `PhaseName` (9 phases)

```text
collect_perceptions
retrieve_memories
plan_actions
validate_actions
execute_actions
store_memories
observe_behavior
emit_metrics
step_world
```

Full phase walkthrough: [08_SIMULATION_ENGINE.md](08_SIMULATION_ENGINE.md).

### Logging / cost / ethics / evaluation / gateway shapes

#### `EngineLogRecord` overview

Closed union of `record_type` values written to `events.jsonl` (via the logger):

| `record_type` | Typical payload |
|---------------|-----------------|
| `perception_collected` | `perception` |
| `memory_retrieved` | `memory` |
| `action_proposed` | `proposed_action` |
| `action_validated` | `decision` |
| `action_executed` | `action_result` |
| `memory_stored` | `record` |
| `behavior_observed` | reserved; MVP engine does **not** emit this to events |
| `metrics_emitted` | float `payload` |
| `world_stepped` | `delta` |
| `fallback_triggered` | `failure_reason` |
| `execution_order` | `agent_ids` |
| `state_snapshot` | `states` |

Common header fields: `schema_version`, `causal_trace_id`, `run_id`, `tick`, `phase`, `sequence_no`, optional `agent_id`, `is_replay`.

#### Other artifact-shaped models

| Model | Artifact / use |
|-------|----------------|
| `CostLogRow` | one `cost_logs.csv` row (tokens, latency, costs, cache_hit, …) |
| `EthicsAuditRecord` | `ethics_audit.json` |
| `EvaluationReport` | `evaluation.json` |
| `LLMRequest` / `LLMResponse` | gateway-internal request/response |
| `PARENT_RNG_STREAM_NAMES` | the four parent stream name literals |

---

## Who creates / who consumes (summary map)

```mermaid
flowchart TB
  YAML[YAML configs] --> Loaders
  Loaders --> SimCfg[SimulationConfig]
  Loaders --> ExpCfg[ExperimentConfig]
  SimCfg --> Engine
  ExpCfg --> Controller
  Controller --> Manifests[ExperimentManifest / RunManifest]
  Adapter[EnvironmentAdapter] --> AgentState
  Adapter --> Perception
  Adapter --> ValidationDecision
  Adapter --> ActionResult
  Policy[PolicyEngine] --> ActionProposal
  Memory[MemoryEngine] --> MemoryContext
  Memory --> ExperienceRecord
  Observer[BehaviorObserver] --> BehavioralSnapshot
  Engine --> EngineLogRecord
  Engine --> BehavioralSnapshot
  CostGate --> CostLogRow
  EthicsGate --> EthicsAuditRecord
  MacroEval --> EvaluationReport
```

| Object | Typical creator | Typical consumers |
|--------|-----------------|-------------------|
| `SimulationConfig` | YAML loader / tests | engine, controller |
| `ExperimentConfig` | YAML loader / tests | controller, ethics, factories |
| `AgentState` | adapter | adapter, engine logs, replay |
| `Perception` | adapter | memory, policy, observer |
| `ActionProposal` | policy (or engine fallback `WaitAction`) | validate, execute, memory, observer |
| `ActionResult` | adapter execute | memory, observer, logs |
| `BehavioralSnapshot` | observer | engine → `behavior.jsonl`, evaluation |
| `EngineLogRecord` | engine via logger | replay, debugging, evaluation readers |
| Manifests | controller | provenance, replay, evaluation |

---

## Student checklist

1. Can you explain config vs schema vs runtime vs artifact in one sentence each?
2. Do you know that `max_ticks` is a count, not seconds?
3. Can you name the three action proposal types?
4. Do you know why fallback `ActionResult` must propose `WaitAction`?
5. Do you know which four keys every `RunManifest.stream_seeds` must contain?

Next: [05_RNG_AND_DETERMINISM.md](05_RNG_AND_DETERMINISM.md).
