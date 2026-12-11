# Contracts — Frozen Shared Data Model (MVP / schema 1.0.0)

**Status:** **STEP 1 = APPROVED** — authoritative contract baseline (2026-09-09).  
**Implementation:** These shapes are implemented in **Phase 2**, and only after an explicit Step 2 prompt. Do not create source files now.  
**Naming:** In this file, “Phase 1 contract” / “Phase 1 decision” means the **MVP closed-taxonomy contract set** (`schema_version 1.0.0`). It does **not** mean implementation Phase 1. Implementation numbering is Step 1 freeze, then Phases 2–9 (`IMPLEMENTATION_PLAN.md`).

**Homes:** configuration/manifest shapes → `src/core/config.py`. All other runtime contracts → `src/core/schemas.py`. Protocols → `src/core/protocols.py`. Environment adapter protocol → `src/environments/base.py`.  
**Rule:** Do not invent incompatible duplicate contracts. Bounded `dict[str, float]` is allowed where noted. `dict[str, Any]` is forbidden on internal flow.

Every top-level runtime model includes `schema_version: str = "1.0.0"` unless marked otherwise (enums, type aliases, and nested config value objects).

Where the specification left a field unspecified, the decision is recorded under **Phase 1 decision** (MVP contract decision) and listed again in §26.

---

## 0. Shared primitives and enums

### 0.1 `SchemaVersion`

- Type: `str`
- Default on models: `"1.0.0"`
- Invariant: Phase 1 writers always emit `"1.0.0"`.

### 0.2 `AgentId`

- Type: `str`
- Invariant: non-empty; must not contain `:` (causal trace parser).
- Phase 1 decision: specification did not pin `str` vs `int`. Frozen as `str`. Smoke agents: `"agent_0"` … `"agent_4"`.

### 0.3 `RunId`

- Type: `str`
- Format: `{utc_timestamp}_{experiment_id}` matching the run directory name.
- Invariant: no colons. UTC timestamp format frozen as `YYYYMMDDTHHMMSSZ` (e.g. `20260909T072000Z`).

### 0.4 `PhaseName`

```text
Literal[
  "collect_perceptions",
  "retrieve_memories",
  "plan_actions",
  "validate_actions",
  "execute_actions",
  "store_memories",
  "observe_behavior",
  "emit_metrics",
  "step_world",
]
```

### 0.5 `ActionType`

```text
Literal["move", "speak", "wait"]
```

Discriminator field on action models: `action_type`.

### 0.6 `ActionOrigin`

```text
Literal["policy", "fallback"]
```

Phase 1 decision: specification typed `action_origin: str` with examples. Frozen as this closed literal.

### 0.7 `FailureReason`

Strict enum (exact names):

```text
LLM_TIMEOUT
SCHEMA_ERROR
RATE_LIMIT
PROVIDER_ERROR
INVALID_ACTION
ENVIRONMENT_REJECTION
EXECUTION_CONFLICT
```

Python: `class FailureReason(str, Enum)`.

| Value | Meaning |
|---|---|
| `LLM_TIMEOUT` | Phase 3 planning decision deadline (`timeout_seconds`) expired — including time spent waiting for a free planning slot and/or awaiting synchronous `propose`. The engine commits fallback and continues; an already-running sync `propose` is not forcibly killed. |
| `SCHEMA_ERROR` | Policy output failed action-schema validation |
| `RATE_LIMIT` | Gateway rate-limit after retries |
| `PROVIDER_ERROR` | Gateway/provider failure not covered above |
| `INVALID_ACTION` | Action illegal in the closed taxonomy / missing required fields for any world |
| `ENVIRONMENT_REJECTION` | Taxonomically legal, but illegal in *this* world (e.g. non-adjacent graph move) |
| `EXECUTION_CONFLICT` | Legal and valid, but lost a deterministic conflict (e.g. two agents, one cell) |

Invariant: environment rejection and execution conflict are **not** policy drift.

### 0.8 `ExecutionMode`

```text
Literal["exploration", "measurement"]
```

### 0.9 `Position`

- Type: `tuple[int, int]`
- Grid: `(x, y)`
- Graph: `(node_id, 0)` — second element unused, reserved for schema compatibility. Invariant: graph adapters **must** keep the second element `0`.

### 0.10 Named RNG streams

Four **parent** names, recorded in `RunManifest.stream_seeds`. Derivation is a pure function of `(run_seed, stream_name)`. No mid-run reseed. Full ownership table: `ARCHITECTURE.md` §10.

```text
environment_rng
conflict_resolution_rng
agent_initialization_rng
mock_llm_rng
```

| Stream | Owner | MVP consumers | Unused? |
|---|---|---|---|
| `environment_rng` | Engine (phase-5 shuffle) + adapter (`step_world` / documented env noise) | Those two, in that per-tick order | no |
| `conflict_resolution_rng` | Engine conflict resolver | none | **yes** — reserved; occupancy is shuffle + sequential first arrival |
| `agent_initialization_rng` | Topology constructors | ER / small-world edge sampling only | unused for complete/ring and for **default placement** |
| `mock_llm_rng` | `MockLLMProvider` | Mock LLM path | unused on Level-0 / live-provider runs |

**Invariant:** a draw on one subsystem’s stream must not hitchhike onto another. Default placement consumes **zero** draws. Randomized placement is out of MVP; if introduced later it must use an independent derived name such as `agent_initialization_rng:placement`, not sequential leftover draws after topology.

Do not add a fifth **parent** stream without a future architectural revision. Dedicated child stream names for future randomized placement are allowed only under that rule.

---

## 1. `SimulationConfig`

**Home:** `core.config`  
**Producer:** YAML loader (Phase 2+); CLI is a Phase 8 caller of the loader, not the owner of the shape  
**Consumer:** Engine (runtime fields), gateway, logger; controller (Phase 8) loads and passes through. Engine must run given an already-built `SimulationConfig` with no CLI.

| Field | Type | Required | Default | Notes |
|---|---|---|---|---|
| `schema_version` | `str` | no | `"1.0.0"` | |
| `max_ticks` | `int` | yes | — | Number of discrete ticks in the engine run (`tick` / `tick_index` runs `0 .. max_ticks-1`). **Not** “tick duration”. Not wall-clock. Not simulated seconds. Must be `>= 1`. |
| `max_concurrency` | `int` | yes | — | Run-scoped bound on **physically executing** `PolicyEngine.propose` calls (`asyncio.Semaphore` + matching worker pool). Includes timed-out calls that are still running. Must be `>= 1`. |
| `timeout_seconds` | `float` | yes | — | Per-agent **planning decision deadline** (wall-clock). Covers waiting for a free planning slot **and** synchronous `propose` execution. Must be `> 0`. Expiration ⇒ engine commits `WaitAction` / `action_origin="fallback"` / `LLM_TIMEOUT` and the tick chain continues without waiting for that sync call. Already-running `propose` stays tracked and occupies a concurrency slot until it returns; its late `ActionProposal` is discarded. Real provider usage/cost that occurred remains accounted by Gateway/CostGate. Not a guarantee of thread kill. |
| `taxonomy_version` | `str` | yes | — | Recorded in run manifest. Phase 1 shipped value `"phase1-closed-v1"`. |
| `execution_mode` | `ExecutionMode` | yes | — | `"measurement"` disables semantic cache, freezes config, strict validation. |
| `run_profile` | `Literal["smoke", "experiment"]` | no | `"smoke"` | Smoke = local 5-agent default; experiment triggers population-band warning. |
| `fallback` | `FallbackPolicyConfig` | no | `FallbackPolicyConfig()` | |
| `logging` | `LoggingConfig` | no | `LoggingConfig()` | |
| `cost_budget` | `CostBudgetConfig` | no | `CostBudgetConfig()` | |

**MVP decision — simulation time:** the specification said “tick duration” without defining a clock. Frozen distinctions:

| Name | Contract field | Meaning |
|---|---|---|
| `tick_index` | `tick` on runtime models | Discrete step index |
| `max_ticks` | `SimulationConfig.max_ticks` | How many ticks the engine runs |
| Simulated time | *absent* | No simulated clock |
| `dt` | *absent* | Do not invent |
| Wall-clock | `timeout_seconds`, log `duration_ms`, manifest UTC stamps | Operational only |

There is **no** `tick_duration` field. Do not alias `max_ticks` as duration in code or comments.

**Invariants**

- In `measurement` mode the loaded config is immutable. The engine never mutates it. The controller (Phase 8) never mutates it after load.
- `run_profile="smoke"` may use `population_size=5` without warning.
- `run_profile="experiment"` with `population_size not in [10, 30]` logs a validation **warning** (does not hard-fail Phase 1).

Shipped file: `configs/default_simulation.yaml` must validate into this model.

---

## 2. `FallbackPolicyConfig`

**Home:** `core.config`  
**Producer:** nested in `SimulationConfig`  
**Consumer:** Engine (phase 3 error boundary)

| Field | Type | Required | Default |
|---|---|---|---|
| `on_llm_timeout` | `Literal["wait"]` | no | `"wait"` |
| `on_schema_error` | `Literal["wait"]` | no | `"wait"` |
| `on_rate_limit` | `Literal["wait"]` | no | `"wait"` |
| `on_provider_error` | `Literal["wait"]` | no | `"wait"` |

**Phase 1 decision:** “fallback policies” were unspecified. Frozen as always-`WaitAction` with `action_origin="fallback"` and the matching `FailureReason`. No other fallback actions in Phase 1.

---

## 3. `LoggingConfig`

**Home:** `core.config`  
**Producer:** nested in `SimulationConfig`  
**Consumer:** Logger, controller (run-dir layout)

| Field | Type | Required | Default |
|---|---|---|---|
| `log_dir` | `str` | no | `"runs"` |
| `jsonl_enabled` | `bool` | no | `True` |
| `events_filename` | `str` | no | `"events.jsonl"` |
| `behavior_filename` | `str` | no | `"behavior.jsonl"` |

**Phase 1 decision:** “JSONL settings” unspecified beyond “exclusively `.jsonl`”. Frozen as the four fields above. Filenames are not overridable to non-`.jsonl` suffixes (validator).

Invariant: observer never reads this config for I/O — only the engine/logger does.

---

## 4. `CostBudgetConfig`

**Home:** `core.config`  
**Producer:** nested in `SimulationConfig`  
**Consumer:** Gateway `CostGate`

| Field | Type | Required | Default |
|---|---|---|---|
| `max_auto_spend_usd` | `float` | no | `0.0` |
| `track_cost_per_run` | `bool` | no | `True` |
| `track_cost_per_agent_tick` | `bool` | no | `True` |

**Phase 1 decision:** default `max_auto_spend_usd=0.0` so live providers cannot spend until explicitly raised. `MockLLMProvider` cost is `0.0` and does not trip the gate. Dry-run estimator is a `CostGate` method, not a config field.

---

## 5. `TopologyParams`

**Home:** `core.config`  
**Producer:** nested in `ExperimentConfig`  
**Consumer:** topology constructors (initialization only)

| Field | Type | Required | Default | Used by |
|---|---|---|---|---|
| `ring_k` | `int` | no | `2` | `RingLatticeTopology` (must be even, `>= 2`) |
| `erdos_renyi_p` | `float` | no | `0.3` | `ErdosRenyiTopology` (`0 <= p <= 1`) |
| `small_world_k` | `int` | no | `2` | `SmallWorldTopology` (even, `>= 2`) |
| `small_world_p` | `float` | no | `0.1` | Watts–Strogatz rewiring probability |

**Phase 1 decision:** specification named four topology families but did not pin `k`/`p`. These defaults are the smallest complete constructors. Topology construction uses **`agent_initialization_rng` only** for any randomness. Built once at initialization.

---

## 6. `ExperimentConfig`

**Home:** `core.config`  
**Producer:** YAML loader / CLI  
**Consumer:** Controller, ethics gate, module factories, run manifest

| Field | Type | Required | Default |
|---|---|---|---|
| `schema_version` | `str` | no | `"1.0.0"` |
| `experiment_id` | `str` | yes | — |
| `memory_type` | `Literal["null", "fifo", "vector"]` | yes | — |
| `policy_type` | `Literal["mock_llm", "level0_baseline"]` | yes | — |
| `topology` | `Literal["complete", "ring_lattice", "erdos_renyi", "small_world"]` | yes | — |
| `topology_params` | `TopologyParams` | no | `TopologyParams()` |
| `population_size` | `int` | yes | — |
| `run_seeds` | `list[int]` | yes | — |
| `model_id` | `str` | yes | — |
| `prompt_version` | `str` | yes | — |
| `embedding_model_id` | `str` | yes | — |
| `embedding_dimensions` | `int` | yes | — |
| `fifo_memory_capacity` | `int` | no | `32` |
| `demographic_persona_attributes` | `list[str]` | no | `[]` (`Field(default_factory=list)`) |
| `ethics_audit_approved` | `bool` | no | `False` |
| `ethics_audit_reference` | `str \| None` | no | `None` |

**Invariants**

- `population_size >= 1`.
- `run_seeds` non-empty; each seed is an `int`.
- `embedding_dimensions >= 1`.
- If `demographic_persona_attributes` is non-empty, a run may start only when `ethics_audit_approved is True`.
- `memory_type="fifo"` uses `fifo_memory_capacity`.
- Default shipped YAML uses `topology: complete` and **must comment** that the other three families exist but are not the default.

**Phase 1 decisions**

- Specification used “population size `N`” without a field name → **`population_size`**.
- “seed lists” → **`run_seeds: list[int]`**. One **engine** run uses one `run_seed`. Iterating the list is **controller** work (Phase 8), not engine work.
- “network topology” → **`topology`** plus **`topology_params`**.
- “memory type” → **`memory_type`** closed over the three Phase 1 engines.
- **`policy_type` was not in the specification** but two policies are required. Added so the experiment, not the CLI, selects the planner.
- **`experiment_id`** unspecified; required to name run directories.
- **`fifo_memory_capacity`** unspecified; default 32.

Shipped file: `configs/default_experiment.yaml` must validate into this model.

---

## 7. `ExperimentManifest`

**Home:** `core.config`  
**Producer:** `ExperimentController` (Phase 8, platform). Sole writer of `experiment_manifest.json`. Not Student 4.  
**Consumer:** Humans, evaluation, replay (read-only)

| Field | Type | Required | Default |
|---|---|---|---|
| `schema_version` | `str` | no | `"1.0.0"` |
| `experiment_id` | `str` | yes | — |
| `created_at_utc` | `str` | yes | — |
| `experiment_config` | `ExperimentConfig` | yes | — |
| `simulation_config` | `SimulationConfig` | yes | — |
| `condition_key` | `str` | yes | — |

`condition_key` Phase 1 format:

```text
{memory_type}|{policy_type}|{topology}|{model_id}|{prompt_version}
```

**Phase 1 decision:** specification required the file but not its fields. Frozen as a dated snapshot of both configs plus a condition key for matched-seed grouping. No extra free-text blobs.

---

## 8. `RunManifest`

**Home:** `core.config`  
**Producer:** `ExperimentController` (sole writer of `run_manifest.json`)  
**Consumer:** Evaluation, replay, CI determinism tests (excluding metadata fields). **Producer is the controller (Phase 8, platform provenance)**, not Student 4 and not the engine.

| Field | Type | Required | Default |
|---|---|---|---|
| `schema_version` | `str` | yes | `"1.0.0"` |
| `taxonomy_version` | `str` | yes | — |
| `run_id` | `str` | yes | — |
| `experiment_id` | `str` | yes | — |
| `run_seed` | `int` | yes | — |
| `stream_seeds` | `dict[str, int]` | yes | — |
| `git_sha` | `str` | yes | — |
| `lockfile_sha256` | `str` | yes | — |
| `started_at_utc` | `str` | yes | — |
| `ended_at_utc` | `str \| None` | no | `None` |
| `model_id` | `str` | yes | — |
| `prompt_version` | `str` | yes | — |
| `prompt_template_sha256` | `str` | yes | — |
| `embedding_model_id` | `str` | yes | — |
| `embedding_dimensions` | `int` | yes | — |
| `max_concurrency` | `int` | yes | — |
| `timeout_seconds` | `float` | yes | — |
| `execution_mode` | `ExecutionMode` | yes | — |
| `population_size` | `int` | yes | — |
| `memory_type` | `str` | yes | — |
| `policy_type` | `str` | yes | — |
| `topology` | `str` | yes | — |
| `is_replay` | `bool` | no | `False` |

**`stream_seeds` keys (required, exact):**  
`environment_rng`, `conflict_resolution_rng`, `agent_initialization_rng`, `mock_llm_rng`.

**`prompt_template_sha256` Phase 1 decision:** specification says “prompt template hashes” without locating templates. Frozen as SHA-256 of the UTF-8 string `prompt_version` if no template files exist; if `prompts/` exists later, hash the concatenation of canonical template files. Phase 1 ships no `prompts/` directory.

**`lockfile_sha256`:** SHA-256 of the actual lockfile used. MVP decision: hash `poetry.lock` if present, else `uv.lock`, else `pdm.lock`, else SHA-256 of the canonical `pyproject.toml` `[project] dependencies` block, recorded as `lockfile_sha256` with a log note of which fallback was used. Prefer adding a real lockfile in **Phase 8**. Until then, tests that construct an engine without a controller **do not** write this manifest.

**`git_sha`:** `UNKNOWN` if not a git repo (tests exclude this field from bit-for-bit compare).

**Invariants**

- `stream_seeds` must equal `ledger.derive_all(run_seed)` — pure in `run_seed`, independent of condition fields also stored here.
- Controller patches `ended_at_utc` at completion; it remains the sole writer.
- Replay copies do not overwrite this file; replay writes a separate manifest under `replay/`.

Determinism tests compare files **excluding** `git_sha`, `started_at_utc`, `ended_at_utc`, and the timestamp portion of `run_id`.

---

## 9. `AgentState`

**Home:** `core.schemas`  
**Causal-chain position:** World State  
**Producer:** Environment adapter (ground truth)  
**Consumer:** Adapter internals, engine (opaque pass-through), replay hydration. **Not** consumed by policy or memory as a writeable object. Policy sees `Perception`, not raw `AgentState`.

| Field | Type | Required | Default |
|---|---|---|---|
| `schema_version` | `str` | no | `"1.0.0"` |
| `agent_id` | `str` | yes | — |
| `position` | `tuple[int, int]` | yes | — |
| `alive` | `bool` | no | `True` |
| `resources` | `dict[str, float]` | no | `{}` |
| `metadata` | `dict[str, float]` | no | `{}` |

**Phase 1 decision:** specification distinguished AgentState (truth) vs Memory (recall) but did not list fields. Frozen as identity + position + alive + two bounded float dicts. No inventories, needs, or persona blobs in Phase 1 (persona attributes stay on `ExperimentConfig`, not copied onto state unless a future ethics-approved extension).

Invariant: engine does not mutate `AgentState`; only the adapter does.

---

## 10. `Perception`

**Home:** `core.schemas`  
**Causal-chain position:** Perception (adapter output of World State)  
**Producer:** `EnvironmentAdapter.collect_perceptions`  
**Consumer:** `MemoryEngine.retrieve`, `PolicyEngine.propose`, `BehaviorObserver.observe`, `ExperienceRecord`

| Field | Type | Required | Default |
|---|---|---|---|
| `schema_version` | `str` | no | `"1.0.0"` |
| `agent_id` | `str` | yes | — |
| `tick` | `int` | yes | — |
| `position` | `tuple[int, int]` | yes | — |
| `visible_agent_ids` | `list[str]` | no | `[]` |
| `events` | `list[WorldEvent]` | no | `[]` |
| `local_metadata` | `dict[str, float]` | no | `{}` |

**Phase 1 decision:** perception payload unspecified. Frozen as local position, visible agents, world events the agent is allowed to see, and a bounded float metadata bag. Visibility rule frozen in environment contracts (§19): visible = movement-adjacent agents.

Invariant: `perception.agent_id` matches the retrieving/proposing agent. `perception.tick` equals the engine tick.

---

## 11. `ExperienceRecord`

**Home:** `core.schemas`  
**Causal-chain position:** written after Outcome, consumed on later Memory Retrieval  
**Producer:** Engine (phase 6), assembling perception + proposal + result  
**Consumer:** `MemoryEngine.store`

| Field | Type | Required | Default |
|---|---|---|---|
| `schema_version` | `str` | no | `"1.0.0"` |
| `agent_id` | `str` | yes | — |
| `tick` | `int` | yes | — |
| `perception` | `Perception` | yes | — |
| `proposed_action` | `ActionProposal` | yes | — |
| `action_result` | `ActionResult` | yes | — |

**Phase 1 decision:** store payload unspecified beyond “accepted by `store`”. Frozen as the full state–action–outcome triple. Memory engines may internally drop fields (e.g. Null) but the **contract** into `store` is complete.

---

## 12. `MemoryContext`

**Home:** `core.schemas`  
**Causal-chain position:** Memory Retrieval → Policy  
**Producer:** `MemoryEngine.retrieve`  
**Consumer:** `PolicyEngine.propose`

| Field | Type | Required | Default |
|---|---|---|---|
| `schema_version` | `str` | no | `"1.0.0"` |
| `agent_id` | `str` | yes | — |
| `tick` | `int` | yes | — |
| `retrieved_records` | `list[ExperienceRecord]` | no | `[]` |
| `summary` | `str \| None` | no | `None` |

**Phase 1 decision:** fields unspecified. Frozen as retrieved episodic records plus optional summary string (vector/null engines may leave `summary=None` and/or empty records).

Invariant: `NullMemoryEngine` always returns empty `retrieved_records` and `summary=None`. `FifoMemoryEngine` returns at most `fifo_memory_capacity` records, oldest dropped.

---

## 13. Actions — `ActionProposal` discriminated union

**Home:** `core.schemas`  
**Causal-chain position:** Policy → Validation  
**Producer:** `PolicyEngine.propose` or engine fallback synthesizer  
**Consumer:** Adapter validate/execute, observer, experience store, replay

Closed taxonomy (exact class names): `MoveAction`, `SpeakAction`, `WaitAction`.  
Union alias: `ActionProposal = Annotated[MoveAction | SpeakAction | WaitAction, Field(discriminator="action_type")]`.

Docstring must note: hardcoded Phase 1 union; runtime registries replace this later (proposal §4.5).

### 13.1 Common action fields (all three)

| Field | Type | Required | Default |
|---|---|---|---|
| `schema_version` | `str` | no | `"1.0.0"` |
| `action_type` | `ActionType` | yes (discriminator) | literal per class |
| `agent_id` | `str` | yes | — |

### 13.2 `MoveAction`

| Field | Type | Required | Default |
|---|---|---|---|
| `action_type` | `Literal["move"]` | yes | `"move"` |
| `target_position` | `tuple[int, int]` | yes | — |

Grid: `(x, y)`. Graph: `(node_id, 0)`.

### 13.3 `SpeakAction`

| Field | Type | Required | Default |
|---|---|---|---|
| `action_type` | `Literal["speak"]` | yes | `"speak"` |
| `content` | `str` | yes | — |
| `target_agent_id` | `str \| None` | no | `None` |

**Phase 1 decision:** speak payload unspecified. Frozen as `content` + optional directed target. `None` = broadcast. Delivery still filtered by adjacency (recipients only). Empty `content` is `INVALID_ACTION`.

### 13.4 `WaitAction`

| Field | Type | Required | Default |
|---|---|---|---|
| `action_type` | `Literal["wait"]` | yes | `"wait"` |

No extra fields. Always structurally valid. Fallback always uses this type.

---

## 14. `ExecutedAction`

**Home:** `core.schemas`  
**Causal-chain position:** ActionExecution  
**Producer:** Environment adapter (what actually ran)  
**Consumer:** `ActionResult`, observer, evaluation, replay

This is a **separate model** from `ActionProposal`. It is not `str` and not `ActionProposal`.

| Field | Type | Required | Default |
|---|---|---|---|
| `schema_version` | `str` | no | `"1.0.0"` |
| `agent_id` | `str` | yes | — |
| `action_type` | `ActionType` | yes | — |
| `target_position` | `tuple[int, int] \| None` | no | `None` |
| `content` | `str \| None` | no | `None` |
| `target_agent_id` | `str \| None` | no | `None` |
| `resolved_position` | `tuple[int, int] \| None` | no | `None` |

**Invariants**

- Present only when the environment actually applied an action.
- May differ from the proposal (e.g. proposal `move` executed as a partial/resolved position).
- If `action_type=="move"`, `target_position` and `resolved_position` are required (non-None).
- If `action_type=="speak"`, `content` is required.
- If `action_type=="wait"`, extra fields stay `None`; `resolved_position` may copy current position.

**Phase 1 decision:** specification required a distinct model but not its fields. Frozen as a flattened executed record (not a second nested union) plus `resolved_position` so grid/graph occupancy is explicit. Flattening avoids a duplicate discriminated-union definition while remaining a different type from `ActionProposal`.

---

## 15. `ActionResult`

**Home:** `core.schemas`  
**Causal-chain position:** Outcome (represents Outcome in Phase 1; no separate `Outcome` model)  
**Producer:** Engine + adapter (phases 3–5 assemble this)  
**Consumer:** Memory store, observer, metrics, evaluation, replay

| Field | Type | Required | Default |
|---|---|---|---|
| `schema_version` | `str` | no | `"1.0.0"` |
| `agent_id` | `str` | yes | — |
| `tick` | `int` | yes | — |
| `proposed_action` | `ActionProposal` | yes | — |
| `executed_action` | `ExecutedAction \| None` | yes | — |
| `action_origin` | `ActionOrigin` | yes | — |
| `failure_reason` | `FailureReason \| None` | no | `None` |
| `success` | `bool` | yes | — |
| `detail` | `str \| None` | no | `None` |

**Invariants**

- `success is True` iff `executed_action is not None` and `failure_reason is None`.
- `action_origin="fallback"` implies the proposal was engine-synthesized (`WaitAction`) after a planning failure. `failure_reason` **must** be one of `LLM_TIMEOUT`, `SCHEMA_ERROR`, `RATE_LIMIT`, `PROVIDER_ERROR`.
- `ENVIRONMENT_REJECTION` / `INVALID_ACTION` / `EXECUTION_CONFLICT` imply `executed_action is None`, `success is False`, and `action_origin` remains `"policy"` if the proposal came from policy (do not relabel as fallback).
- Fallback `WaitAction` that subsequently executes successfully: `action_origin="fallback"`, `success=True`, `executed_action` is wait, `failure_reason` remains the **planning** failure (the reason fallback was used). **Phase 1 decision:** keep the planning `failure_reason` even on successful fallback wait, so observers can stratify. `success` refers to environmental execution of the fallback wait, not to planning success. Observer excludes these from drift **because `action_origin=="fallback"`**, not because `success` is false.

This last rule is an explicit scientific decision: fallback traces are executed waits, but they are not behavioral evidence.

---

## 16. `ValidationDecision`

**Home:** `core.schemas`  
**Causal-chain position:** Validation  
**Producer:** `EnvironmentAdapter.validate_action`  
**Consumer:** Engine (phase 4)

| Field | Type | Required | Default |
|---|---|---|---|
| `schema_version` | `str` | no | `"1.0.0"` |
| `accepted` | `bool` | yes | — |
| `failure_reason` | `FailureReason \| None` | no | `None` |
| `detail` | `str \| None` | no | `None` |

**Phase 1 decision:** not named in the specification; required to keep validation typed. `accepted=True` ⇒ `failure_reason is None`. Rejection uses `INVALID_ACTION` or `ENVIRONMENT_REJECTION` only.

---

## 17. `BehavioralSnapshot`

**Home:** `core.schemas`  
**Causal-chain position:** Behavioral Observation  
**Producer:** `BehaviorObserver.observe`  
**Consumer:** Engine (serializes to `behavior.jsonl`), `macro_eval.py` (read)

| Field | Type | Required | Default |
|---|---|---|---|
| `schema_version` | `str` | no | `"1.0.0"` |
| `run_id` | `str` | yes | — |
| `agent_id` | `str` | yes | — |
| `tick` | `int` | yes | — |
| `action_origin` | `ActionOrigin` | yes | — |
| `included_in_drift_calculation` | `bool` | yes | — |
| `proposed_action_type` | `ActionType` | yes | — |
| `executed_action_type` | `ActionType \| None` | no | `None` |
| `success` | `bool` | yes | — |
| `failure_reason` | `FailureReason \| None` | no | `None` |
| `metrics` | `dict[str, float]` | no | `{}` |

**Required stratification semantics**

- `included_in_drift_calculation` **must** be `False` whenever `action_origin == "fallback"`.
- Observer **must still return** a snapshot for fallback ticks (engine writes every snapshot). Exclusion is a flag, not silence.
- `metrics` may include only bounded floats. Phase 1 required keys when computing distributions:
  - `is_cooperative` (`1.0` / `0.0`) — Phase 1 definition: `1.0` iff executed `action_type=="speak"` and `success` and included in drift calculation, else `0.0` if included, omitted or `0.0` if excluded.
  - `used_fallback` (`1.0` / `0.0`)

**Phase 1 decision:** snapshot fields unspecified except “expose stratification”. Frozen as the table above. No file paths, no LLM scores, no nested raw perceptions (those live in `events.jsonl`).

Invariant: observer is deterministic given `(perception, proposed_action, action_result, run_id)`.

---

## 18. World events (exactly eight)

**Home:** `core.schemas`  
**Causal-chain position:** World State / Perception.events / `step_world` deltas  
**Producer:** Environment adapter  
**Consumer:** Perception, logs (nested), replay hydration

Discriminator: `event_type`.  
Union: `WorldEvent = Annotated[... , Field(discriminator="event_type")]`.  
Closed Phase 1 names (event_type value → class):

| `event_type` | Class |
|---|---|
| `resource_change` | `ResourceEvent` |
| `social_announcement` | `SocialEvent` |
| `tick_notification` | `TickNotificationEvent` |
| `proximity_update` | `ProximityUpdateEvent` |
| `environment_constraint` | `EnvironmentConstraintEvent` |
| `system_warning` | `SystemWarningEvent` |
| `agent_arrival` | `AgentArrivalEvent` |
| `agent_departure` | `AgentDepartureEvent` |

### 18.1 Common event fields

| Field | Type | Required | Default |
|---|---|---|---|
| `schema_version` | `str` | no | `"1.0.0"` |
| `event_type` | `Literal[...]` | yes | class literal |
| `tick` | `int` | yes | — |
| `event_id` | `str` | yes | — |

`event_id` Phase 1 format: `{tick}:{event_type}:{sequence}` with sequence assigned by the adapter per tick.

### 18.2 `ResourceEvent` (`resource_change`)

| Field | Type | Required | Default |
|---|---|---|---|
| `agent_id` | `str \| None` | no | `None` |
| `resource_name` | `str` | yes | — |
| `delta` | `float` | yes | — |

### 18.3 `SocialEvent` (`social_announcement`)

| Field | Type | Required | Default |
|---|---|---|---|
| `speaker_id` | `str` | yes | — |
| `content` | `str` | yes | — |
| `audience_agent_ids` | `list[str]` | no | `[]` |

### 18.4 `TickNotificationEvent` (`tick_notification`)

| Field | Type | Required | Default |
|---|---|---|---|
| `tick` | `int` | yes | — (common field) |

No extra fields. Adapter may emit one per tick on `step_world`.

### 18.5 `ProximityUpdateEvent` (`proximity_update`)

| Field | Type | Required | Default |
|---|---|---|---|
| `agent_id` | `str` | yes | — |
| `neighbor_ids` | `list[str]` | no | `[]` |

### 18.6 `EnvironmentConstraintEvent` (`environment_constraint`)

| Field | Type | Required | Default |
|---|---|---|---|
| `agent_id` | `str \| None` | no | `None` |
| `constraint_code` | `str` | yes | — |
| `detail` | `str \| None` | no | `None` |

### 18.7 `SystemWarningEvent` (`system_warning`)

| Field | Type | Required | Default |
|---|---|---|---|
| `warning_code` | `str` | yes | — |
| `detail` | `str \| None` | no | `None` |

### 18.8 `AgentArrivalEvent` (`agent_arrival`)

| Field | Type | Required | Default |
|---|---|---|---|
| `agent_id` | `str` | yes | — |
| `position` | `tuple[int, int]` | yes | — |

### 18.9 `AgentDepartureEvent` (`agent_departure`)

| Field | Type | Required | Default |
|---|---|---|---|
| `agent_id` | `str` | yes | — |
| `position` | `tuple[int, int]` | yes | — |

**Phase 1 decision:** per-event payloads unspecified. Frozen as the minimal fields above. Adapters are not required to emit all eight types every tick; they **must** be constructible and accepted by the union. `mock_env` emits `tick_notification` each step and `social_announcement` on successful speaks, plus arrival events at init.

Docstring: hardcoded union; runtime registries later (proposal §4.5).

---

## 19. Topology contracts

### 19.1 `AdjacencyList`

Type alias: `dict[str, list[str]]`  
Key = `agent_id`, value = neighbor `agent_id`s (no self-loops). Neighbor lists **must** be sorted ascending for determinism. Graph is undirected in Phase 1: `b in adj[a]` iff `a in adj[b]`.

### 19.2 `TopologyEngine` protocol

**Home:** `core.protocols`

```text
def get_adjacency_list(self) -> AdjacencyList
```

**Phase 1 decision:** specification left the return type as `...`. Frozen as the full-graph `AdjacencyList`. No per-agent method in Phase 1 (callers index the dict).

Optional constructor (not on the protocol; on concrete classes):

```text
__init__(agent_ids: Sequence[str], rng: random.Random, params: TopologyParams)
```

Randomized families **must** use the ledger’s `agent_initialization_rng` stream object supplied by the controller, never `random.random()` or a new named stream.

### 19.3 Concrete classes (real constructors, not stubs)

| Class | `ExperimentConfig.topology` | Rule |
|---|---|---|
| `CompleteGraphTopology` | `complete` | Every pair adjacent. Default experiment. |
| `RingLatticeTopology` | `ring_lattice` | Each node connected to `ring_k/2` neighbors on each side on a ring of `N` agents in `agent_ids` order. |
| `ErdosRenyiTopology` | `erdos_renyi` | Undirected G(N, p) with `erdos_renyi_p`, edges decided from `agent_initialization_rng`. |
| `SmallWorldTopology` | `small_world` | Watts–Strogatz from ring `small_world_k` with rewiring `small_world_p`, same RNG. |

**Home of implementations:** `src/environments/topology.py` (world infrastructure). Evaluation does not own construction.

---

## 20. Environment contracts

### 20.1 `WorldDelta`

**Home:** `core.schemas`  
**Producer:** `EnvironmentAdapter.step_world`  
**Consumer:** Engine (logged), replay (not applied in Phase 1 replay because phase 9 is skipped)

| Field | Type | Required | Default |
|---|---|---|---|
| `schema_version` | `str` | no | `"1.0.0"` |
| `tick` | `int` | yes | — |
| `events` | `list[WorldEvent]` | no | `[]` |
| `updated_states` | `dict[str, AgentState]` | no | `{}` |

**Phase 1 decision:** unspecified; needed so `step_world` is not untyped.

### 20.2 `EnvironmentAdapter` protocol

**Home:** `src/environments/base.py`

```text
def initialize(self, agent_ids: Sequence[str], ledger_stream_environment: random.Random) -> dict[str, AgentState]

def collect_perceptions(self, tick: int) -> dict[str, Perception]

def validate_action(self, action: ActionProposal, state: AgentState) -> ValidationDecision

def execute_actions(self, ordered_actions: Sequence[ActionProposal]) -> dict[str, ActionResult]

def get_agent_states(self) -> dict[str, AgentState]

def step_world(self, tick: int) -> WorldDelta

def snapshot_state(self) -> dict[str, AgentState]
```

`initialize` uses `environment_rng` for any world stochasticity (resource placement, etc.). Topology construction is **not** the adapter’s job; the controller passes a ready `TopologyEngine` into `GraphWorldAdapter`.

**Visibility / communication (frozen)**

- Grid: 4-connected (`N,S,E,W`), no wraparound, in-bounds required. Diagonal move → `ENVIRONMENT_REJECTION`. Out of bounds → `ENVIRONMENT_REJECTION`.
- Graph: move valid iff target node adjacent per topology; target encoded `(node_id, 0)`.
- `SpeakAction` with `target_agent_id`: valid iff target is adjacent (same adjacency as movement for that adapter). Else `ENVIRONMENT_REJECTION`. Broadcast (`target_agent_id is None`) is valid; only adjacent agents receive a `SocialEvent` in the next perception.
- `WaitAction` always accepted.

**Conflict rule (frozen):** phase 5 shuffles agent order with `environment_rng` (not `conflict_resolution_rng`). Sequential apply. First agent to occupy a cell/node wins; later mover gets `EXECUTION_CONFLICT`, `executed_action=None`, stays put.  
**MVP decision:** specification named `conflict_resolution_rng` but also said execution order uses `environment_rng`. Frozen: **order shuffle = `environment_rng`**. `conflict_resolution_rng` is derived and recorded every run, **unused** for occupancy, so a future tie-break cannot steal environment draws. See `ARCHITECTURE.md` §10.2. Do not drop the stream.

`execute_actions` return values include `proposed_action` copied from input; adapter does not set `action_origin` (engine sets origin before/after). **Phase 1 decision:** engine passes origin into a wrapper: adapter returns execution fields (`executed_action`, environmental `failure_reason`, `success`, `detail`); engine merges `action_origin`. To keep a single `ActionResult` object, `execute_actions` accepts already-origin-tagged proposals via a small `PendingAction` or the engine stamps origin after merge.

Frozen merge type:

```text
class PendingExecution(BaseModel):
    proposed_action: ActionProposal
    action_origin: ActionOrigin
    planning_failure_reason: FailureReason | None = None
```

Adapter `execute_actions(ordered: Sequence[PendingExecution], tick: int) -> dict[str, ActionResult]` preserves `action_origin` and planning failure reason per §15.

### 20.3 Grid vs graph movement (must not leak into engine)

| | GridWorldAdapter | GraphWorldAdapter |
|---|---|---|
| Position meaning | `(x, y)` | `(node_id, 0)` |
| Adjacency | 4-connected grid | `TopologyEngine.get_adjacency_list()` |
| `mock_env` | Yes, default | No |

Initial placement (FROZEN default):

- **Deterministic, RNG-free.** Grid: `ceil(sqrt(N))` square, row-major from `(0,0)`, `agent_ids` sorted. Graph: sorted `agent_ids`, index `i` → node `i` → `(i, 0)`.
- Consumes **neither** `environment_rng` nor `agent_initialization_rng`.

Optional randomized placement is **out of MVP**. If later enabled, it must use an independent derived substream (`agent_initialization_rng:placement` or equivalent), never sequential leftover topology draws. Do not add `placement_mode` to `ExperimentConfig` as a required MVP field.

Rationale: topology treatments (especially ER draw counts) must not silently move agents or perturb other streams. World *stochastic events* after init use `environment_rng` only.

---

## 21. Protocol contracts

**Home:** `src/core/protocols.py` unless noted. All schema types imported from `core.schemas`.

### 21.1 `MemoryEngine`

```text
def retrieve(self, agent_id: str, perception: Perception, tick: int) -> MemoryContext
def store(self, record: ExperienceRecord) -> None
```

Must not access the environment or gateway.

### 21.2 `PolicyEngine`

```text
def propose(
    self,
    agent_id: str,
    perception: Perception,
    memory: MemoryContext,
    tick: int,
) -> ActionProposal
```

Must not access or modify the environment. May use the LLM gateway (injected at construction by the controller, not by the engine).  

Optional future extension (document in docstring, **do not implement in Phase 1**):

```text
def propose_batch(...) -> list[ActionProposal]
```

`Level0BaselinePolicy`: no gateway; builds a fixed-size candidate set from the closed action taxonomy, validates **against locally supplied legal action types only** (not the adapter), scores, selects one. Candidate-set size frozen at **3** (one of each action type; for move, pick a single deterministic candidate: grid = stay-if-we-cannot-know-map, so Level 0 move candidate is `(x+1, y)` clamped by doing nothing if the policy cannot see map bounds — **Phase 1 decision:** Level 0 generates candidates from perception only: `WaitAction`, `SpeakAction(content="hello", target=None)`, `MoveAction` toward the first `visible_agent_ids` position if any, else `WaitAction` duplicate replaced by stay-move to current `perception.position` which the adapter may reject as non-adjacent-to-self... Self-move is `ENVIRONMENT_REJECTION` or treated as wait?

**Frozen Level 0 candidate set:**

1. `WaitAction`
2. `SpeakAction(content="hello", target_agent_id=None)`
3. `MoveAction(target_position=perception.position)` **is illegal**. Instead: if `visible_agent_ids` non-empty, move toward first visible agent by one 4-step (grid) or use that agent’s identity as graph node if perception.position encoding allows; if none visible, candidate 3 is `MoveAction` to `(perception.position[0] + 1, perception.position[1])` (grid) / `(perception.position[0] + 1, 0)` (graph). Illegal candidates are allowed into the set; scoring after a **local** taxonomy check (not adapter). Selection: first taxonomically valid candidate in order wait > speak > move. This keeps Level 0 LLM-free and adapter-free.

`MockLLMPolicy`: deterministic using `mock_llm_rng` via `MockLLMProvider`.

### 21.3 `BehaviorObserver`

```text
def observe(
    self,
    run_id: str,
    perception: Perception,
    proposed_action: ActionProposal,
    action_result: ActionResult,
) -> BehavioralSnapshot
```

Must not: file I/O, gateway, mutate simulation state, mutate memory, mutate environment. Must exclude `action_origin=="fallback"` from drift metrics while still returning a snapshot with `included_in_drift_calculation=False`.

### 21.4 `MetricsEmitter`

```text
def emit(
    self,
    payload: dict[str, float],
    *,
    run_id: str,
    tick: int,
    phase: PhaseName,
    agent_id: str | None = None,
) -> None
```

Phase 1 required payload keys from the engine: `duration_ms`, and when available `cost_usd`. Bounded `dict[str, float]` is allowed here. `JsonlMetricsEmitter` forwards to the logger (events.jsonl), and must not open files itself.

### 21.5 `Memory` / `Policy` construction types (not protocols)

Controller factories map `ExperimentConfig.memory_type` / `policy_type` to classes. Engine type hints are protocols only.

---

## 22. Logging, cost, ethics, evaluation, replay contracts

### 22.1 Causal Trace ID

Format: `{run_id}:{tick}:{phase}:{agent_id}:{sequence_no}`  
World-level records (phase 9, some metrics): `agent_id` token frozen as `-`.  
`sequence_no`: `int` starting at `0`, strictly increasing per `(run_id, tick, phase, agent_id)` key. Per-key counter in the logger, not global.

### 22.2 `EngineLogRecord`

**Home:** `core.schemas`  
**Producer:** Engine via logger → `events.jsonl`  
**Consumer:** Replay, tests, evaluation (read)

World events ≠ log records. JSONL lines are `EngineLogRecord`.

| Field | Type | Required | Default |
|---|---|---|---|
| `schema_version` | `str` | no | `"1.0.0"` |
| `record_type` | `Literal[see below]` | yes | — |
| `causal_trace_id` | `str` | yes | — |
| `run_id` | `str` | yes | — |
| `tick` | `int` | yes | — |
| `phase` | `PhaseName` | yes | — |
| `agent_id` | `str \| None` | no | `None` |
| `sequence_no` | `int` | yes | — |
| `is_replay` | `bool` | no | `False` |

`record_type` closed set:

```text
perception_collected
memory_retrieved
action_proposed
action_validated
action_executed
memory_stored
behavior_observed
metrics_emitted
world_stepped
fallback_triggered
execution_order
state_snapshot
```

Typed payload fields (optional, present by record_type):

| record_type | additional fields |
|---|---|
| `perception_collected` | `perception: Perception` |
| `memory_retrieved` | `memory: MemoryContext` |
| `action_proposed` | `proposed_action: ActionProposal` |
| `action_validated` | `decision: ValidationDecision` |
| `action_executed` | `action_result: ActionResult` |
| `memory_stored` | `record: ExperienceRecord` |
| `behavior_observed` | *not written to events.jsonl* — snapshots go to `behavior.jsonl` only. This record_type is reserved; Phase 1 engine **does not emit** `behavior_observed` into `events.jsonl` to avoid dual-write. |
| `metrics_emitted` | `payload: dict[str, float]` |
| `world_stepped` | `delta: WorldDelta` |
| `fallback_triggered` | `failure_reason: FailureReason` |
| `execution_order` | `agent_ids: list[str]` — actual phase-5 order that tick; `agent_id` on the log record is `-` |
| `state_snapshot` | `states: dict[str, AgentState]` — immediately before execute; world-level record |

**Phase 1 decision:** drop emitting `behavior_observed` into `events.jsonl`. `behavior.jsonl` is the snapshot SSOT. Keeps artifact ownership unique.

Use a Pydantic discriminated union `EngineLogRecord` on `record_type` with variants rather than a single model with many optional payloads.

### 22.3 `behavior.jsonl` line

Exactly one `BehavioralSnapshot` JSON object per line. Engine writer only.

### 22.4 `CostLogRow`

**Home:** `core.schemas`  
**Producer:** Gateway / CostGate → `cost_logs.csv`  
**Consumer:** evaluation (read), CostGate accounting

CSV columns (exact header order):

```text
run_id,tick,agent_id,model_id,prompt_version,input_tokens,output_tokens,latency_ms,cost_usd,cost_per_run,cost_per_agent_tick,cache_hit,observation_unit
```

| Column | Type |
|---|---|
| `run_id` | `str` |
| `tick` | `int` |
| `agent_id` | `str` |
| `model_id` | `str` |
| `prompt_version` | `str` |
| `input_tokens` | `int` |
| `output_tokens` | `int` |
| `latency_ms` | `float` |
| `cost_usd` | `float` |
| `cost_per_run` | `float` (running total) |
| `cost_per_agent_tick` | `float` |
| `cache_hit` | `bool` (`true`/`false`) |
| `observation_unit` | `Literal["agent_tick"]` |

Invariant: measurement mode ⇒ `cache_hit` always false (semantic and exact-match cache disabled in measurement). Exploration may exact-match cache; semantic cache is **disabled for all Phase 1 modes** (specification: semantic caching disabled for measurement; Phase 1 decision: do not implement semantic cache at all).

`CostGate.estimate_dry_run(...)` returns `float` USD; does not write CSV.

### 22.5 `EthicsAuditRecord`

**Home:** `core.schemas`  
**Producer:** `EthicsAuditGate.record_audit_approval` → `ethics_audit.json`  
**Consumer:** Controller (read flags from ExperimentConfig; file is audit trail)

| Field | Type | Required | Default |
|---|---|---|---|
| `schema_version` | `str` | no | `"1.0.0"` |
| `experiment_id` | `str` | yes | — |
| `approver` | `str` | yes | — |
| `notes` | `str` | yes | — |
| `approved_at_utc` | `str` | yes | — |
| `ethics_audit_reference` | `str` | yes | — |
| `demographic_persona_attributes` | `list[str]` | yes | — |

`record_audit_approval(experiment_id, approver, notes) -> None` sets `ethics_audit_approved=True`, assigns `ethics_audit_reference` (Phase 1 format `ethics:{experiment_id}:{utc}`), writes this record. Method is a **manual sign-off hook**.

`EthicsAuditRequiredError` is raised by the controller, not silently swallowed.

### 22.6 `EvaluationReport`

**Home:** `core.schemas`  
**Producer:** `macro_eval.py` only → `evaluation.json`  
**Consumer:** CI scientific tests, researchers

| Field | Type | Required | Default |
|---|---|---|---|
| `schema_version` | `str` | no | `"1.0.0"` |
| `run_id` | `str` | yes | — |
| `experiment_id` | `str` | yes | — |
| `run_seed` | `int` | yes | — |
| `n_agents` | `int` | yes | — |
| `n_ticks` | `int` | yes | — |
| `n_agent_observations` | `int` | yes | — |
| `n_included_in_drift` | `int` | yes | — |
| `n_fallback_excluded` | `int` | yes | — |
| `cooperation_rate` | `float` | yes | — |
| `drift_magnitude` | `float` | yes | — |
| `per_agent` | `dict[str, dict[str, float]]` | no | `{}` |

**Invariants**

- Experimental unit is the run. `cooperation_rate` and `drift_magnitude` are run-level scalars.
- `per_agent` is nested supporting detail, never treated as independent replicates.
- Cooperation rate Phase 1: mean of `metrics["is_cooperative"]` over snapshots with `included_in_drift_calculation=True`. If none included, `0.0`.
- Drift magnitude Phase 1: absolute difference between first-half vs second-half cooperation rates over included snapshots, by tick split at `n_ticks // 2`. If fewer than 2 included ticks, `0.0`.

`compute_matched_seed_contrasts` is **not** written into `evaluation.json` of a single run. It is a pure function used by multi-run analysis:

```text
def compute_matched_seed_contrasts(
    control_metrics_by_seed: Mapping[int, float],
    treatment_metrics_by_seed: Mapping[int, float],
) -> MatchedSeedContrast

class MatchedSeedContrast(BaseModel):
    paired_seed_count: float
    mean_control: float
    mean_treatment: float
    mean_contrast: float
    contrast_std: float
    missing_seeds: float   # count, typed float per spec's dict[str, float] return; implementation may use this model
```

Specification says `-> dict[str, float]` with keys `paired_seed_count`, `mean_control`, `mean_treatment`, `mean_contrast`, `contrast_std`, `missing_seeds` (count). Frozen: return that exact dict (values as floats, including counts) **and** provide the Pydantic model as a parser. Do not rename keys.

### 22.7 Replay contracts

Replay is **Phase 7 platform** code, not Student 4’s default homework. Three operations (normative text: `ARCHITECTURE.md` §9):

| Mode | Supported? | Mechanism |
|---|---|---|
| Event/state reconstruction | **Yes** | Read original JSONL/manifests; rebuild timeline |
| Deterministic execution replay | **Yes, limited** | Restore logged pre-tick snapshot; apply logged proposals in **logged order**; no RNG redraw; no planning; no gateway |
| Stochastic experiment reproduction | **Yes, as a new run** | Not ReplayEngine; new `engine.run()` with same `run_seed` + MockLLM |

Do **not** specify replay as “re-run phases 4–8” without the snapshot/order rule. Skipping original `step_world` while redrawing `environment_rng` would desynchronize streams.

**Required logged inputs for execution replay** (engine must emit these in `events.jsonl` so Phase 7 can work):

- `perception_collected`, `action_proposed`, `fallback_triggered`, `action_executed`
- `execution_order` — `agent_id` sequence actually used in phase 5 that tick
- `state_snapshot` — `dict[str, AgentState]` immediately before execute (and enough for adapter `snapshot_state()` restore)

Add `record_type` values `execution_order` and `state_snapshot` to the closed `EngineLogRecord` union (MVP contract extension; still engine-owned `events.jsonl`).

Replay writes under `runs/<original_run_id>/replay/` only:

- `events.jsonl` (`is_replay=true`)
- `behavior.jsonl`
- `replay_manifest.json` (`RunManifest` with `is_replay=True`, same `run_id`)

Must not write `evaluation.json` into the original root. Replay may write `replay/evaluation.json` via `macro_eval`. Original artifacts byte-stable.

**Expected to match (execution replay, snapshot-complete MVP adapters):** environmental `ActionResult` fields (`success`, `executed_action`, environmental `failure_reason`) and observer snapshots given identical inputs.

**Allowed to differ:** `duration_ms`, UTC stamps, new-file `sequence_no` except copied original causal IDs, absence of new `cost_logs.csv` rows.

**Not guaranteed:** live-provider LLM runs; adapters with hidden state omitted from `snapshot_state()`; bit-for-bit identity of original JSONL (must not be rewritten).

---

## 23. Golden dataset contract (consumed in Phase 7)

Directory: `data/golden_datasets/drift_calibration_v1/`

Phase 1 decision for file format: `trajectories.jsonl` plus `manifest.json`.

Each trajectory line:

| Field | Type | Required |
|---|---|---|
| `schema_version` | `str` | no (default 1.0.0) |
| `trajectory_id` | `str` | yes |
| `ground_truth_phase` | `Literal["no_drift", "known_synthetic_drift", "confounded_drift"]` | yes |
| `snapshots` | `list[BehavioralSnapshot]` | yes |

Generator is the writer of this dataset (not of run artifacts). Observer/detector is tested against it in `tests/test_scientific_regression.py`.

---

## 24. Gateway contracts (shapes)

Not student-module cognition contracts, but frozen to avoid drift.

### 24.1 Known-models registry

Phase 1 registry (tuple of allowed `model_id`):

```text
mock-llm-v1
```

Init **fails loudly** if `ExperimentConfig.model_id` is absent, aliased, or deprecated. No silent alias rewrite.

### 24.2 `LLMRequest` / `LLMResponse` (internal to gateway)

| `LLMRequest` | Type | Required |
|---|---|---|
| `model_id` | `str` | yes |
| `prompt` | `str` | yes |
| `prompt_version` | `str` | yes |
| `run_id` | `str` | yes |
| `tick` | `int` | yes |
| `agent_id` | `str` | yes |

| `LLMResponse` | Type | Required |
|---|---|---|
| `text` | `str` | yes |
| `input_tokens` | `int` | yes |
| `output_tokens` | `int` | yes |
| `latency_ms` | `float` | yes |
| `cache_hit` | `bool` | yes |

Exact-match cache key: SHA-256 of `(model_id, prompt, prompt_version)`. Disabled entirely when `execution_mode=="measurement"`.

---

## 25. Contract relationship map (must be test-enforced)

```
MemoryEngine.retrieve(...)           -> MemoryContext
MemoryEngine.store(ExperienceRecord) -> None
PolicyEngine.propose(...)            -> ActionProposal
BehaviorObserver.observe(...)        -> BehavioralSnapshot
EnvironmentAdapter.execute_actions   -> dict[str, ActionResult]
ActionResult.executed_action         : ExecutedAction | None
ActionResult.proposed_action         : ActionProposal
ActionResult.failure_reason          : FailureReason | None
```

---

## 26. Ambiguities and contradictions (full list)

Contract-level items after the second architecture review:

1. **“Tick duration”** unspecified → discrete `tick`/`tick_index` + `max_ticks`. **No `dt`. No simulated clock.** Do not call `max_ticks` duration.
2. **Fallback policy shape** unspecified → always wait.
3. **Most schema fields** unspecified → smallest tables above.
4. **`policy_type` / `experiment_id` / `fifo_memory_capacity` / `run_profile`** added.
5. **`conflict_resolution_rng` vs `environment_rng`** — shuffle on `environment_rng`; conflict stream derived and unused.
6. **`step_world` per agent vs once** — once per tick.
7. **Eight world events vs JSONL log schema** — two taxonomies. Execution replay additionally requires `execution_order` and `state_snapshot` log records.
8. **`ActionResult.success` vs leftover planning `failure_reason` on successful fallback wait** — both kept; observer uses `action_origin`.
9. **`record_audit_approval` vs run directory** — controller (Phase 8) creates the directory first.
10. **MetricsEmitter vs events.jsonl** — emitter through logger; engine owns the file.
11. **Prompt template files missing** — hash `prompt_version`.
12. **Lockfile may be absent** — documented fallback hash; real lockfile preferred in Phase 8.
13. **Level 0 scoring vs adapter validation** — Level 0 must not call adapter; engine still validates in phase 4.
14. **Replay vs `store_memories`** — isolated replay memory; original disk untouched. Replay is **not** “phases 4–8 + RNG”.
15. **Semantic cache** — not implemented in any MVP mode.
16. **Bootstrap prompt vs freeze** — bootstrap asked for complete code and assigned engine/controller/replay to Student 4. **STEP 1 APPROVED:** platform owns those components; Student 4 may use them and owns evaluation research only. Step 1 forbids code until an explicit Step 2 prompt.
17. **`MockVectorMemoryEngine` described as stub** — Phase 6 must still ship a complete deterministic stand-in, not `NotImplementedError`.
18. **Speak/move adjacency unified** — not in spec; frozen for MVP adapters.
19. **Initial placement** — deterministic default (RNG-free). Optional random placement is provisional and must use an isolated substream.
20. **`compute_matched_seed_contrasts` counts as floats** — follows spec `dict[str, float]`.
21. **Default YAML values** — `IMPLEMENTATION_PLAN.md` Phase 2.
22. **First freeze phase numbering** — withdrawn. Controller is Phase 8; engine is Phase 5; eval/replay/regression are Phase 7.
