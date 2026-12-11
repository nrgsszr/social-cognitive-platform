# Architecture — Generative Societies Simulation Laboratory

**Status:** **STEP 1 = APPROVED** — authoritative Architecture & Contract Freeze baseline (2026-09-09).  
**Step 2:** May begin only after an explicit Step 2 implementation prompt. **Do not implement production source, create source files, or start Phase 2 in this turn.**  
**Authority:** See `docs/FREEZE_MATRIX.md`. Together with the other `docs/` freeze files, this document is the baseline for all subsequent phases.

**Package / repo name:** `generative-society-platform`  
**Import root:** src-layout (`package-dir = {"" = "src"}`).  
**Language:** Python 3.10+, Pydantic v2. Raw `Dict[str, Any]` is prohibited on internal data flow.

**Implementation numbering (FROZEN):**

```
Step 1 — Architecture & Contract Freeze
Phase 2 — Foundation / Contracts
Phase 3 — Infrastructure
Phase 4 — Environment / Topology
Phase 5 — Simulation Engine
Phase 6 — Student Modules
Phase 7 — Evaluation / Replay / Scientific Regression
Phase 8 — Controller / CLI / CI / End-to-End Integration
Phase 9 — Final Audit
```

There is no implementation Phase 1. The controller is **Phase 8**, not an engine-phase file.

---

## 1. System architecture

The platform is a **modular, data-driven, cognition-blind kernel** for studying LLM-mediated multi-agent dynamics (silicon sampling).

Two ownership planes must not be collapsed:

| Plane | What it is | Who owns it scientifically |
|---|---|---|
| **Laboratory platform** | Contracts, ledger, logger, gateway, ethics, adapters, **simulation engine**, **replay engine**, **controller**, CLI, CI, provenance manifests | The platform (shared laboratory). Not a student thesis module. |
| **Student research modules** | Memory; Planning; Behavioral observation/drift; Evaluation metrics / `Δs` | Students 1–4 as specified below |

```
                         CLI  (Phase 8, not scientific core)
                           │  no simulation logic
                           ▼
              ExperimentController  (Phase 8, platform orchestrator)
                           │  wires • ethics • manifests • run dirs
           ┌───────────────┼────────────────┐
           ▼               ▼                ▼
     EthicsAuditGate  SimulationEngine   macro_eval
                      (Phase 5 kernel)   (Student 4 research)
                           │
     ┌────────────┬────────┼────────┬────────────┐
     ▼            ▼        ▼        ▼            ▼
  Adapter    Memory    Policy   Observer    MetricsEmitter
  (world)    (S1)      (S2)     (S3)        (logger-backed)
```

The engine is a **scheduler and causal-chain enforcer**. It does not implement memory, planning, drift science, world physics, experiment iteration, or CLI parsing.

---

## 2. Student ownership vs platform capability

### 2.1 Student 1 — Memory

| | |
|---|---|
| Scientific ownership | Memory architectures, retrieval, retention, what the agent believes it experienced |
| Software ownership | `src/modules/memory/**` |
| Platform dependencies | `MemoryEngine` protocol, `MemoryContext`, `ExperienceRecord` |
| Forbidden | Environment, gateway, observer, evaluation, engine internals, controller, CLI, file artifact writes |

### 2.2 Student 2 — Planning

| | |
|---|---|
| Scientific ownership | Planning procedures, candidate generation, LLM-mediated choice, Level-0 baselines |
| Software ownership | `src/modules/planning/**` |
| Technical interface | **`PolicyEngine`** is a platform protocol, not the science. Planning *implements* `propose(...)`. |
| Platform dependencies | `PolicyEngine`, `ActionProposal`, `Perception`, `MemoryContext`; LLM gateway **only** for LLM policies |
| Forbidden | Environment adapter, `AgentState` mutation, observer, evaluation, engine internals, controller |

Do not say “the policy engine is Student 2’s architecture.” Student 2 owns planning research behind a frozen interface.

### 2.3 Student 3 — Behavioral Dynamics / Evolution

| | |
|---|---|
| Scientific ownership | Behavioral measurement, drift detection, fallback stratification, golden-dataset calibration |
| Software ownership | `src/modules/behavior/**` (`observer.py`, `golden_dataset_generator.py`) |
| Platform dependencies | `BehaviorObserver`, `BehavioralSnapshot`, read-only perception/proposal/result |
| Forbidden | Gateway, file I/O inside `observer.py`, mutating world/memory/engine, controller |

`behavior.jsonl` is written by the **engine** (platform). That is not Student 3 software ownership of the artifact.

### 2.4 Student 4 — Cognitive Architecture & Evaluation

| | |
|---|---|
| Scientific ownership | Cognitive-architecture *questions*, run-level metrics, matched-seed contrasts (`Δs`), evaluation methodology |
| Software ownership (research) | `src/modules/evaluation/**` (`macro_eval.py`, contrast helpers) |
| Platform capabilities **used by** Student 4 | Engine, controller, replay, manifests, ledger, logger — **not** Student 4 implementations merely because evaluation needs them |
| Forbidden as “Student 4 homework by default” | `core/engine.py`, `core/controller.py`, `modules/replay/**`, ledger, logger, ethics, gateway, CI |

The original bootstrap listed engine, controller, and replay under Student 4. That is a **staffing/process** suggestion, not scientific ownership. **STEP 1 APPROVED:** those components are **platform**. Student 4 may use evaluation, replay, provenance, controller, and other platform capabilities, but does **not** own or define them. See `FREEZE_MATRIX.md`.

Student 4 may *call* replay and read manifests; Student 4 does not own provenance infrastructure.

---

## 3. Controller vs engine vs CLI vs evaluation vs replay

### A. Simulation Engine (`core.engine`)

| | |
|---|---|
| Responsibility | Run the 9-phase tick loop for **one** `run_id` / `run_seed` in a caller-supplied directory |
| May call | `EnvironmentAdapter`, `MemoryEngine`, `PolicyEngine`, `BehaviorObserver`, `MetricsEmitter`, logger, ledger **streams already created** |
| Must never call | CLI, controller, `macro_eval`, replay, YAML loaders, ethics gate, gateway directly (policy may, engine must not) |
| Scientific core? | **Yes** — it is the laboratory kernel |
| Owns simulation state? | **During the run**, via the adapter; it does not persist manifests |
| Mutate experiment config? | **Never** |
| Independently usable without CLI? | **Required.** Phase 5 tests construct it directly. |

### B. Controller / Run Orchestrator (`core.controller`)

| | |
|---|---|
| Responsibility | Composition root: load typed configs, ethics check, create run dir, write manifests, construct the object graph, invoke `engine.run()` once per seed, invoke evaluation after the last tick’s `emit_metrics()` |
| May call | Config loaders, ethics gate, ledger (derive streams), factories for adapters/modules, engine, `macro_eval`, logger setup |
| Must never call | Tick phase internals, adapter physics APIs except through engine, `PolicyEngine.propose` itself |
| Scientific core? | **No** — orchestration and provenance |
| Owns simulation state? | **No** |
| Mutate experiment config? | **No**, except that `EthicsAuditGate.record_audit_approval` (not the controller body) may flip ethics fields and write `ethics_audit.json` |
| Implementation phase | **Phase 8** |

The controller must not duplicate the 9-phase loop, conflict shuffle, or fallback synthesis. If it grows phase logic, it has become a second engine — a freeze violation.

### C. CLI (`run_simulation.py`)

| | |
|---|---|
| Responsibility | Parse arguments, resolve YAML paths, call the controller, set process exit code |
| May call | `core.config` loaders, `ExperimentController` |
| Must never call | Engine, adapters, ledger draws, student modules, evaluation internals |
| Scientific core? | **No** |
| Owns simulation state? | **No** |
| Mutate experiment config? | **No** |
| Implementation phase | **Phase 8** |

Smoke defaults (10 ticks, 5 agents) are **CLI/controller profile values**, not engine constants.

### D. Evaluation (`modules/evaluation/macro_eval.py`)

| | |
|---|---|
| Responsibility | Read artifacts; write **one** `evaluation.json` per run directory; compute run-level metrics and `compute_matched_seed_contrasts` |
| May call | Filesystem reads of owned artifacts; Pydantic parsers |
| Must never call | Engine tick APIs, `PolicyEngine`, `MemoryEngine.retrieve` as live cognition, gateway, adapter mutations |
| Scientific core? | **Yes, as measurement science** — not as simulation dynamics |
| Owns simulation state? | **No** |
| Mutate experiment config? | **No** |
| Implementation phase | **Phase 7** |
| Student | Student 4 research implementation |

### E. Replay (`modules/replay/replay_engine.py`)

| | |
|---|---|
| Responsibility | Analysis/reproduction from **recorded** artifacts (see §9). Platform capability. |
| May call | Artifact readers, adapter `snapshot` restore, engine **replay-safe** APIs that exclude planning, observer, `macro_eval` on the replay directory |
| Must never call | `PolicyEngine`, LLM gateway, original-run overwrites, CLI |
| Scientific core? | **No** (instrument). Student 4 may use it; Student 4 does not own it by default |
| Owns simulation state? | Only an isolated replay instance; never the original run’s state |
| Mutate experiment config? | **No** |
| Implementation phase | **Phase 7** |

---

## 4. Layer boundaries

A layer may depend only on layers below it.

| Layer | Name | Location | May depend on | Must not depend on |
|---|---|---|---|---|
| L0 | Contracts | `core/schemas.py`, `core/config.py`, `core/protocols.py` | Pydantic, stdlib | Everything else |
| L1 | Infrastructure | ledger, gateway, ethics, logger | L0 | Engine, modules, adapters |
| L2 | Environment | `environments/` | L0, L1 ledger | Memory, policy, observer, gateway, evaluation |
| L3 | Engine kernel | `core/engine.py` | L0, logger/ledger, `EnvironmentAdapter` protocol | Concrete grid/graph, student classes, evaluation, replay, controller, CLI |
| L4 | Cognition | `modules/memory/`, `modules/planning/` | L0, gateway (planning only), `mock_llm_rng` | Environment, engine internals, observer, evaluation |
| L5 | Observation | `modules/behavior/observer.py` | L0 schemas | Gateway, environment, engine, file I/O |
| L6 | Evaluation / replay | `modules/evaluation/`, `modules/replay/` | Artifacts + protocols | Live cognition path |
| L7 | Composition edge | `core/controller.py`, `run_simulation.py` | L0–L6 as wiring | Must not sit *inside* the tick loop |

**Hard rules**

- Engine is **cognition-blind** and **environment-agnostic**.
- Cognition is **environment-blind**.
- Observer is **non-interventionist**.
- Evaluation is **post-hoc**.
- Replay is **planning-blind** and **gateway-blind**.
- Controller/CLI are **not** the scientific kernel.

---

## 5. Module responsibilities (platform)

### 5.1 `core.config`

SSOT for configuration and manifest **shapes**. YAML becomes Pydantic immediately.

Owns: `SimulationConfig`, `ExperimentConfig`, `LoggingConfig`, `CostBudgetConfig`, `FallbackPolicyConfig`, `TopologyParams`, `RunManifest`, `ExperimentManifest`, loaders.

### 5.2 `core.schemas`

SSOT for runtime data. Discriminated unions for actions and world events. Top-level models carry `schema_version: str = "1.0.0"`.

### 5.3 `core.protocols`

`MemoryEngine`, `PolicyEngine`, `BehaviorObserver`, `TopologyEngine`, `MetricsEmitter`.  
`EnvironmentAdapter` lives in `environments/base.py` (environment owns the port definition).

### 5.4 `core.engine`

9-phase loop. Injected protocols. Writes `events.jsonl` and `behavior.jsonl`. No YAML, no ethics, no manifests, no evaluation.

### 5.5 `core.controller` (Phase 8)

See §3.B.

### 5.6 `core.gateway`

Pinned-model registry, exact-match cache (off in `measurement`), retries, `MockLLMProvider`, `CostGate`. Sole writer of `cost_logs.csv`. Replay must not call it. Engine must not call it.

### 5.7 `core.ledger`

See §10.

### 5.8 `core.ethics`

Procedural gate, not a bias detector. Sole writer of `ethics_audit.json`. Enforced by the controller at run start (Phase 8), testable in isolation from Phase 3.

### 5.9 Environments

- `base.py` — adapter protocol
- `adapters/grid_adapter.py`, `graph_adapter.py`
- `mock_env.py` — default mock on grid
- `topology.py` — four real families; evaluation may **read** adjacency, not construct graphs

### 5.10 `utils/logger.py`

structlog JSONL. Causal Trace ID `run_id:tick:phase:agent_id:sequence_no` with a **per-key** `sequence_no`.

---

## 6. Dependency direction

```
config YAML → core.config → core.schemas → core.protocols
                                              ↓
                         ledger / logger / gateway / ethics
                                              ↓
                                    environments (adapters, topology)
                                              ↓
                                         core.engine
                                              ↑
                    memory / planning / observer  (injected, not imported by engine)
                                              ↓
                    evaluation / replay   (post-hoc; Phase 7)
                                              ↓
                    controller / CLI      (composition; Phase 8)
```

Forbidden library imports: engine → concrete adapters or student packages; planning/memory → `environments`; observer → gateway or I/O; evaluation → live `PolicyEngine` / gateway; replay → `PolicyEngine` / gateway; CLI → engine/adapters.

Controller **wiring** may import concretes. That is the composition edge.

---

## 7. Simulation lifecycle

### 7.1 Engine lifecycle (scientific kernel; Phase 5)

Given already-built dependencies:

1. Accept `run_id`, `run_dir`, `SimulationConfig`, streams, adapter, cognition, observer.
2. For `tick` from `0` to `max_ticks - 1`, run the 9 phases.
3. Stop. Do not evaluate. Do not patch manifests (there may be none).

### 7.2 Controller lifecycle (Phase 8; not part of the kernel)

1. Load `SimulationConfig` / `ExperimentConfig` via loaders.
2. Warn if `run_profile="experiment"` and `population_size ∉ [10, 30]`.
3. Ethics gate; possibly `EthicsAuditRequiredError`.
4. For each `run_seed` in `run_seeds`: derive streams, create `run_id`, create directory, write manifests, construct graph, `engine.run()`, `macro_eval`, patch `ended_at_utc`.

The engine does not iterate seeds. Seed iteration is orchestration.

### 7.3 Tick lifecycle — 9 phases, this exact order

`tick` (`tick_index`) runs `0 .. max_ticks-1`.

| # | Phase | Scope | Call |
|---|---|---|---|
| 1 | `collect_perceptions` | all agents | adapter |
| 2 | `retrieve_memories` | per agent | memory |
| 3 | `plan_actions` | per agent, concurrent | policy under run-scoped semaphore + `timeout_seconds` decision deadline (Option A: chain continues on timeout; hung sync `propose` keeps its slot) |
| 4 | `validate_actions` | per agent | adapter |
| 5 | `execute_actions` | all agents | shuffle with `environment_rng`, then adapter |
| 6 | `store_memories` | per agent | memory |
| 7 | `observe_behavior` | per agent | observer; engine serializes snapshots |
| 8 | `emit_metrics` | tick / phase | metrics emitter |
| 9 | `step_world` | **world once** | adapter |

Phases 1–8 are agent-set operations (phase 3 concurrent, phase 5 globally ordered). Phase 9 is once per tick, not once per agent.

Fallback on phase-3 failure: engine synthesizes `WaitAction`, `action_origin="fallback"`, specific `FailureReason`. Environmental rejection is not policy drift.

---

## 8. Simulation time

Do **not** call `max_ticks` “tick duration.”

| Concept | Exists in MVP? | Meaning |
|---|---|---|
| `tick` / `tick_index` | **Yes** | Integer index of the discrete synchronous step. Schema field name: `tick`. Range `0 .. max_ticks-1`. |
| `max_ticks` | **Yes** | Number of discrete ticks in **this** engine run. Run length in steps, not a duration. |
| Simulated time (`t` in seconds, clocks, calendars) | **No** | The platform is a discrete-tick simulator. There is no simulated clock. |
| `dt` | **No** | Do not invent a timestep. No physics integrator is in scope. |
| Wall-clock time | **Operational only** | `timeout_seconds` (per-agent planning **decision deadline**, including capacity wait), `duration_ms` (phase timing), `started_at_utc` / `ended_at_utc` (provenance). These are not world physics. `timeout_seconds` does not kill arbitrary synchronous Python; see `CONTRACTS.md` §1 / Option A. |

The specification phrase “tick duration” is treated as an underspecified synonym for **how many ticks to run**, captured by `max_ticks`. That interpretation is FROZEN. A continuous-time world would be a future adapter family and is OPEN / out of MVP.

---

## 9. Replay semantics (do not overclaim)

Three different operations exist. Only some are “replay.”

### 9.1 Event / state reconstruction replay — **SUPPORTED**

Read `events.jsonl`, `behavior.jsonl`, and manifests. Rebuild the timeline of perceptions, proposals, results, and snapshots.

- No world mutation, no RNG, no planning, no gateway.
- Output: in-memory structures and/or annotated copies under `runs/<run>/replay/` marked `is_replay=true`.
- Expected to **match** the original recorded payloads.
- Allowed to differ: nothing in the reconstructed payload; new wrapper metadata (`is_replay`) is additive.

This is log reconstruction, not a new experiment.

### 9.2 Deterministic execution replay — **SUPPORTED, with limits**

Restore a **logged pre-tick world snapshot**, apply **logged** `ActionProposal`s in the **logged execution order**, then validate/execute/store(isolated)/observe/emit.

This is **not** “re-run engine phases 4–8 while also replaying RNG.” Skipping original phase 9 (`step_world`) would desynchronize `environment_rng` if shuffle were redrawn. Therefore:

- **Do not** redraw `environment_rng` during execution replay.
- **Do** persist, per tick: agent-state snapshot, proposals, `action_origin`, planning `failure_reason`, **execution order** (agent_id sequence).
- Restore adapter state from `snapshot_state()` (MVP adapters must be fully captured by that snapshot + topology adjacency).
- Isolated memory instance only.

**Captured inputs**

| Kind | What |
|---|---|
| Actions | Every `ActionProposal`, origin, planning failure reason |
| State | Per-tick `dict[str, AgentState]` before execution; perceptions |
| Order | Logged agent execution sequence |
| Environment | Adapter class name, grid bounds or adjacency list, occupancy implied by states |
| Versions | `schema_version`, `taxonomy_version` |
| Seeds | Recorded in the original manifest (**not consumed** in this mode) |
| Config | Original `SimulationConfig` + `ExperimentConfig` snapshots in manifests (read-only; replay does not re-plan so policy type is informational) |
| Model | `model_id`, `prompt_version`, embedding pins in the original manifest (informational; gateway is not called) |

**Expected to match (same code + same snapshots)**

- `ActionResult.success`, `executed_action`, environmental `failure_reason`
- Observer snapshots given identical inputs (observer is deterministic)
- Relative causal identity of original events when a replayed record corresponds (`run_id` preserved; original trace IDs copied)

**Allowed to differ**

- Wall-clock `duration_ms`, UTC timestamps
- `sequence_no` in **new** replay log files (new logger instance) except where an original ID is explicitly copied
- `cost_logs.csv` (replay does not call the gateway; no new cost rows in the original file)
- Bit-for-bit JSONL of the original run (original files must not change)

**Not guaranteed**

- Hidden adapter state not in `snapshot_state()`
- Future adapters with unlogged endogenous physics (because phase 9 is not re-run in this mode; endogenous effects must already be in the next tick’s logged snapshot if reconstruction is used instead)
- Any live-provider LLM behavior (this mode does not call the model)

Exact deterministic execution replay is therefore **guaranteed only for MVP adapters that are snapshot-complete** and for environment-side results, not as a universal scientific reproducibility theorem.

### 9.3 Stochastic experiment reproduction — **SUPPORTED AS A NEW RUN, NOT AS REPLAY**

A **new** `engine.run()` with the same `run_seed`, same frozen configs, `MockLLMProvider`, `execution_mode="measurement"`. This is what the Phase 8 double-run smoke test measures.

- Calls planning and the mock LLM.
- Consumes RNG streams from scratch in the same order as a live run.
- **Not** `ReplayEngine`.
- Expected to match: artifact payloads **excluding** git SHA, UTC stamps, `run_id` timestamp portion, `duration_ms`, cost latencies.
- **Not guaranteed** for live/non-mock providers, measurement vs exploration cache differences, or machine-dependent timing.

Do not describe ReplayEngine as reproducing an experiment’s stochasticity. Do not claim bit-for-bit scientific reproducibility of third-party LLMs.

---

## 10. RNG stream architecture

**Invariant:** randomness in one conceptual subsystem must not silently alter randomness in another.

Derivation: `derive_stream_seed(run_seed, stream_name) -> int` is a **pure** function of those two values. It must not see memory type, policy type, topology, `N`, or placement mode.

Streams are created **once** at the start of an engine run (by the Phase 5 caller or the Phase 8 controller). **No reseeding** during the run.

Adding a new `rng.random()` call on a stream **will** change all later draws on **that** stream. That is why each stream has a single owner and a documented draw schedule. New consumers need a new derived name, not hitchhiking.

### 10.1 `environment_rng`

| | |
|---|---|
| Purpose | Environmental process noise **and** the phase-5 execution-order shuffle |
| Owner | Simulation engine (shuffle) + environment adapter (`step_world` / init stochasticity) |
| Consumers | Engine phase 5 shuffle; adapter methods that are explicitly documented to use this stream |
| Initialized | Once per run, from `derive(run_seed, "environment_rng")` |
| Reseed? | No |
| Cross-subsystem risk | Shuffle (phase 5) and `step_world` (phase 9) **share** this stream **by design** (same subsystem: world). Draw order is fixed: shuffle then later `step_world` each tick. Memory/policy/observer/topology **must not** draw from it. |

Same-subsystem coupling is documented, not accidental. Topology construction must **not** use this stream (otherwise topology treatments perturb world noise).

### 10.2 `conflict_resolution_rng`

| | |
|---|---|
| Purpose | Reserved for a future non-order occupancy tie-break |
| Owner | Engine conflict resolver (future) |
| Consumers | **None in MVP.** Occupancy uses shuffle-plus-sequential first arrival |
| Initialized | Still derived and recorded every run (matched-seed purity / stable manifest keys) |
| Reseed? | No |
| Why it exists unused | The spec named it **and** specified `environment_rng` shuffle. Using it for occupancy now would either double-draw or change the frozen conflict rule. Keeping it unused preserves a slot that cannot steal `environment_rng` draws later |

Activating it requires a concrete architectural requirement and a future freeze revision. Until then it stays **reserved and unused** (STEP 1 APPROVED).

### 10.3 `agent_initialization_rng`

| | |
|---|---|
| Purpose | Randomized **construction at initialization**, currently topology edge sampling for ER / small-world |
| Owner | Topology constructors |
| Consumers | `ErdosRenyiTopology`, `SmallWorldTopology` only. Complete and ring-lattice consume **zero** draws |
| Initialized | Once per run |
| Reseed? | No |
| Cross-subsystem risk | **High** if placement or environment later hitchhikes on the same `Random` instance: ER consumes many draws, complete consumes none, so later hitchhikers would silently differ across topology treatments |

**Default placement consumes zero draws** (see §11). Randomized placement is **out of MVP**. If introduced later, use an independent derived name, e.g. hash `(run_seed, "agent_initialization_rng:placement")`, so topology draw counts cannot move placement. Do not hitchhike on the topology stream.

Parent key `agent_initialization_rng` remains in `run_manifest.stream_seeds` as specified.

### 10.4 `mock_llm_rng`

| | |
|---|---|
| Purpose | Deterministic mock LLM token/choice generation |
| Owner | `MockLLMProvider` / `MockLLMPolicy` |
| Consumers | Mock LLM path only |
| Initialized | Once per run |
| Reseed? | No |
| Cross-subsystem risk | Level-0 policy, observer, environment, topology must not draw from it. A live provider does not use it. If MockLLM is not called (Level 0 experiment), the stream is derived but unused — same pattern as `conflict_resolution_rng` |

---

## 11. Initial placement

**STEP 1 APPROVED — MVP default:**

- **Deterministic, RNG-free placement**
  - Grid: sorted `agent_ids`, row-major in a `ceil(sqrt(N))` square from `(0, 0)`
  - Graph: sorted `agent_ids`, agent index `i` at node `i` → position `(i, 0)`
- Consumes **neither** `environment_rng` nor `agent_initialization_rng`

**Scientific rationale**

Matched-seed designs compare conditions that share `run_seed` and therefore share `environment_rng` realizations. If switching `topology: complete → erdos_renyi` consumed different numbers of initialization draws and those draws also placed agents, the “topology” treatment would smuggle a placement treatment into every contrast. Default RNG-free placement prevents that.

**STEP 1 APPROVED:** deterministic, RNG-free placement is the MVP default.

Randomized placement is **out of MVP**. It may be introduced later only through a dedicated initialization RNG stream (not leftover topology draws). If a future revision enables it, it must be an explicit config (e.g. `placement_mode="randomized"`) plus an independent derived stream. Topology experiments must not change RNG behavior of other subsystems unless that future flag is on **and** streams stay isolated.

---

## 12. Cognition / environment separation

| Concern | Owner | Ground truth? |
|---|---|---|
| `AgentState` | adapter | Yes |
| `Perception` | adapter, agent-scoped | Observation of truth |
| Memory types | Student 1 | Subjective recall |
| `ActionProposal` | Student 2 via `PolicyEngine` | Intent |
| `ExecutedAction` / `ActionResult` | adapter + engine | What happened |
| `BehavioralSnapshot` | Student 3 | Measurement, not a mutation |

Policy and memory receive `Perception` + `MemoryContext` + ids/tick only.

---

## 13. Environment adapter abstraction

Engine’s only world port: generate perceptions; validate proposals against **that** world; apply in engine-supplied order; return `ActionResult`; `step_world()`.

1. **`GridWorldAdapter`** — `(x, y)`, 4-connected, no wrap.
2. **`GraphWorldAdapter`** — `(node_id, 0)`; move valid iff topology-adjacent; else `ENVIRONMENT_REJECTION`.

Decoupling test (Phase 5, not CLI): same policy+memory through both adapters; 9 phases complete; structurally valid logs; per-adapter determinism; **zero** adapter branching in engine or cognition. Do **not** assert bit-for-bit equality across adapters.

---

## 14. Evaluation boundary

- Not a tick-loop participant (Phase 7 code; Phase 8 invocation).
- Experimental unit = **run (seed)**.
- Sole writer of `evaluation.json`.
- May read artifacts; must not call cognition or gateway.

---

## 15. Configuration boundary

| Object | Meaning |
|---|---|
| `SimulationConfig` | Runtime: `max_ticks`, `max_concurrency`, `timeout_seconds`, fallback, `execution_mode`, `taxonomy_version`, logging, cost |
| `ExperimentConfig` | Design: memory type, policy type, topology, `N`, seeds, model/prompt/embedding, ethics |

`measurement`: no semantic cache (MVP: no semantic cache at all), config immutable after load, strict schema validation.  
`exploration`: exact-match cache allowed.

Default topology in shipped YAML: `complete`. Other families exist as real classes.

---

## 16. Logging / artifact boundary

Run directory: `runs/<utc_timestamp>_<experiment_id>/`

| File | Writer |
|---|---|
| `events.jsonl` | Engine via logger |
| `behavior.jsonl` | Engine (snapshots from observer) |
| `evaluation.json` | `macro_eval.py` |
| `cost_logs.csv` | Gateway / CostGate |
| `ethics_audit.json` | EthicsAuditGate |
| `experiment_manifest.json` | Controller (Phase 8) |
| `run_manifest.json` | Controller (Phase 8) |

Until Phase 8, engine tests pass a temp directory and do not require manifests. That is intentional.

World events ≠ JSONL record types.

---

## 17. Formal causal chain

```
World State → Perception → Memory Retrieval → Policy → ActionProposal
  → Validation → ActionExecution → Outcome → Behavioral Observation
```

Evaluation and replay sit **after** the chain. `Outcome` is `ActionResult` (+ `WorldDelta` for the next tick). No separate `Outcome` model in the MVP contract.

Intent vs execution: environmental rejection/conflict must not be labeled policy drift. Fallback records are excluded from drift calculations but still snapshotted.

---

## 18. What this freeze does not authorize

- Starting Phase 2 / creating production source without an explicit Step 2 implementation prompt
- Redefining the agreed phase map
- Assigning engine/controller/replay/provenance ownership to Student 4
- Calling `max_ticks` “tick duration” or adding `dt`
- Claiming ReplayEngine stochastically reproduces live LLM runs bit-for-bit
- Hitchhiking new RNG consumers on existing streams
- Activating `conflict_resolution_rng` without a concrete future requirement
- Opening closed taxonomies
- Randomized placement in the MVP default path
