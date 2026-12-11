# Data Flow — Formal Causal Chain

**Status:** **STEP 1 = APPROVED** — authoritative baseline (2026-09-09). The engine must execute this chain in order. Evaluation and replay sit outside it.

```
World State
  → Perception
  → Memory Retrieval
  → Policy
  → ActionProposal
  → Validation
  → ActionExecution
  → Outcome
  → Behavioral Observation
```

This is a scientific invariant, not a suggestion. Schema class docstrings in `core.schemas` must state where each model sits.

---

## 1. Chain overview

| Step | Runtime object | Producer | Consumer next |
|---|---|---|---|
| World State | `AgentState`, topology adjacency, adapter-private occupancy | `EnvironmentAdapter` | Perception |
| Perception | `Perception` (may nest `WorldEvent`) | Adapter `collect_perceptions` (phase 1) | Memory retrieve, later observer + experience |
| Memory Retrieval | `MemoryContext` | `MemoryEngine.retrieve` (phase 2) | Policy |
| Policy | (no extra schema; process step) | `PolicyEngine.propose` (phase 3) | ActionProposal |
| ActionProposal | `MoveAction` \| `SpeakAction` \| `WaitAction` | Policy, or engine fallback | Validation |
| Validation | `ValidationDecision` | Adapter `validate_action` (phase 4) | ActionExecution (or skip execute on reject) |
| ActionExecution | `ExecutedAction \| None` | Adapter `execute_actions` (phase 5) | Outcome |
| Outcome | `ActionResult` (+ later `WorldDelta` from phase 9) | Engine merge of origin + adapter result | Memory store, observer |
| Behavioral Observation | `BehavioralSnapshot` | `BehaviorObserver.observe` (phase 7) | Engine write `behavior.jsonl`; later `macro_eval` |

Phase 6 `store_memories` writes `ExperienceRecord` (perception + proposal + result) **after** Outcome and **before** observation. It is not a named box in the chain because it updates subjective memory for *future* ticks’ Memory Retrieval. Engine phase 8 `emit_metrics` instruments the chain; it does not change agent behavior. Engine phase 9 `step_world` updates World State for the *next* tick.

These numbers are **engine tick-phase numbers**, not implementation-plan phases. Implementation Phase 8 is the controller/CLI. Do not conflate them.

---

## 2. Where every major schema sits

### 2.1 Configuration (not on the tick chain)

Loaded once, before tick 0.

| Schema | When | Role |
|---|---|---|
| `SimulationConfig` | Before tick 0, by whatever constructed the engine (tests in implementation Phase 5; controller in Phase 8) | Runtime: ticks, concurrency, timeouts, fallback, execution mode, logging, cost |
| `FallbackPolicyConfig` | Nested | How engine tick-phase 3 failures become fallback waits |
| `LoggingConfig` | Nested | Run-dir JSONL names |
| `CostBudgetConfig` | Nested | CostGate ceilings |
| `ExperimentConfig` | Controller start (Phase 8) or test fixture | Scientific condition |
| `TopologyParams` | Nested | Graph-family parameters |
| `ExperimentManifest` / `RunManifest` | Controller after run dir created (Phase 8) | Provenance; **not** required for the engine to run |

These objects must not be recomputed inside cognition.

### 2.2 World State

| Schema | Role |
|---|---|
| `AgentState` | Ground-truth agent (id, position, alive, resources, metadata) |
| `AdjacencyList` | Ground-truth social/movement neighborhood for graph worlds |
| Adapter-private occupancy maps | Not a shared schema; must not leak into policy |

Cognition never writes these.

### 2.3 Perception

| Schema | Role |
|---|---|
| `Perception` | Subjective, agent-scoped view: position, visible ids, events, local metadata |
| `WorldEvent` union (8 types) | Environment phenomena copied into perception when the agent is allowed to see them |

`WorldEvent` is **not** an `events.jsonl` line. Log lines are `EngineLogRecord`.

### 2.4 Memory Retrieval

| Schema | Role |
|---|---|
| `MemoryContext` | What the agent recalls *now* (retrieved `ExperienceRecord`s + optional summary) |

Input to retrieve: `agent_id`, current `Perception`, `tick`.  
`NullMemoryEngine` returns empty context. Memory must not call the adapter.

### 2.5 Policy → ActionProposal

| Schema | Role |
|---|---|
| `ActionProposal` | Intent (`MoveAction` / `SpeakAction` / `WaitAction`) |
| `LLMRequest` / `LLMResponse` | Gateway-only; not visible to engine except via cost logs |
| `FailureReason` | Attached by engine if propose fails |

Policy inputs: `agent_id`, `Perception`, `MemoryContext`, `tick`. Nothing else.  
On timeout/schema/provider failure the engine **does not call policy again**; it synthesizes `WaitAction` with `action_origin="fallback"`.

Logged: `action_proposed` and possibly `fallback_triggered`.

### 2.6 Validation

| Schema | Role |
|---|---|
| `ValidationDecision` | Adapter: taxonomically-in-this-world legal or not |
| `FailureReason.INVALID_ACTION` | Illegal for any world |
| `FailureReason.ENVIRONMENT_REJECTION` | Illegal in this world (non-adjacent move, out of bounds, speak to non-neighbor) |

Rejected actions still produce an `ActionResult` with `executed_action=None`. They still flow to Outcome → memory → observer so the chain is total (every agent, every tick, one result).

### 2.7 ActionExecution

| Schema | Role |
|---|---|
| `PendingExecution` | Proposal + `action_origin` + optional planning `FailureReason` |
| `ExecutedAction` | What the world actually applied; may differ; absent on failure |

Order: seeded shuffle of agents with `environment_rng`. Sequential apply. Occupancy conflicts → `EXECUTION_CONFLICT`, `executed_action=None`.

This is the Intent vs Execution cut. Drift science must not treat rejection/conflict as policy drift.

### 2.8 Outcome

| Schema | Role |
|---|---|
| `ActionResult` | **The Phase 1 Outcome object**: proposal, executed or none, origin, failure, success, detail |

There is **no** separate `Outcome` class. `WorldDelta` from phase 9 is an additional world-level outcome that feeds the **next** tick’s World State, not the current tick’s observer.

### 2.9 Experience write (off-diagram but causal for later ticks)

| Schema | Role |
|---|---|
| `ExperienceRecord` | `Perception` + `ActionProposal` + `ActionResult` stored by memory |

Happens after Outcome, before observation. Replay uses an isolated memory instance so original artifacts are not mutated.

### 2.10 Behavioral Observation

| Schema | Role |
|---|---|
| `BehavioralSnapshot` | Read-only measurement of the state–action pair |

Observer inputs: `run_id`, `Perception`, `ActionProposal`, `ActionResult`.  
If `action_origin=="fallback"`, snapshot is still produced with `included_in_drift_calculation=False`.  
Engine serializes snapshots to `behavior.jsonl`. Observer does not write files.

### 2.11 Instrumentation (parallel to the chain, not a step)

| Schema | Role |
|---|---|
| `EngineLogRecord` | `events.jsonl` lines with Causal Trace ID |
| `CostLogRow` | Gateway/CostGate `cost_logs.csv` |
| Metrics `dict[str, float]` | `duration_ms`, `cost_usd` via `MetricsEmitter` → logger |

### 2.12 After the chain (not cognition)

| Schema | Role |
|---|---|
| `EvaluationReport` | Run-level aggregates in `evaluation.json` |
| `MatchedSeedContrast` / `dict[str, float]` | Multi-run `Δs` |
| `EthicsAuditRecord` | Procedural sign-off, pre-run |
| Golden `trajectories.jsonl` | Synthetic calibration, not live sim output |

---

## 3. Per-tick sequence with log records

For each tick `t`, for the agent set (except where noted):

```
phase collect_perceptions
  World State ──adapter──► Perception
  log: perception_collected

phase retrieve_memories
  Perception + stored experiences ──memory──► MemoryContext
  log: memory_retrieved

phase plan_actions          (run-scoped semaphore + per-agent decision deadline)
  Perception + MemoryContext ──policy──► ActionProposal
     or engine fallback WaitAction (action_origin=fallback)
     timeout covers capacity-wait + propose; chain continues without draining hung sync workers
  log: action_proposed
  log: fallback_triggered (only if fallback)

phase validate_actions
  ActionProposal ──adapter──► ValidationDecision
  log: action_validated

phase execute_actions       (shuffle by environment_rng; once for all agents)
  PendingExecution[] ──adapter──► ActionResult (Outcome)
  log: execution_order
  log: state_snapshot (immediately before apply)
  log: action_executed

phase store_memories
  Perception + ActionProposal + ActionResult ──► ExperienceRecord ──memory.store
  log: memory_stored

phase observe_behavior
  Perception + ActionProposal + ActionResult ──observer──► BehavioralSnapshot
  write: behavior.jsonl  (engine, not observer)
  (no events.jsonl behavior_observed line)

phase emit_metrics          (tick-level + per-phase duration_ms)
  log: metrics_emitted

phase step_world            (once)
  adapter.step_world ──► WorldDelta ── updates World State for t+1
  log: world_stepped
```

---

## 4. Fallback path (does not skip the chain)

```
Policy failure (timeout / schema / rate limit / provider)
  → WaitAction + action_origin="fallback" + FailureReason
  → Validation (wait always accepted)
  → ActionExecution (wait applies)
  → ActionResult(success=True, executed wait, origin=fallback, planning failure_reason kept)
  → ExperienceRecord stored
  → BehavioralSnapshot(included_in_drift_calculation=False)
```

The chain stays complete. Drift calculators ignore the snapshot’s contribution.

---

## 5. Rejection / conflict path (also does not skip the chain)

```
Policy ActionProposal (origin=policy)
  → Validation reject  OR  Execution conflict
  → ActionResult(success=False, executed_action=None, origin=policy, environmental FailureReason)
  → stored and observed
  → included_in_drift_calculation is True only if origin is policy
    BUT observer must not treat ENVIRONMENT_REJECTION / EXECUTION_CONFLICT as drift signal
```

Phase 1 observer rule: drift/distribution metrics use only `origin=="policy"` **and** do not classify environmental failures as drift. `confounded_drift` golden labels exist to test this.

---

## 6. Data that must not cross certain arrows

| Forbidden flow | Why |
|---|---|
| `AgentState` → PolicyEngine | Policy is perception-only |
| EnvironmentAdapter → MemoryEngine / PolicyEngine | Cognition-blind world; also the reverse is forbidden |
| Gateway → BehaviorObserver | Observer is LLM-free |
| BehavioralSnapshot → Adapter / Memory.store as a mutation | Observation is not intervention |
| EvaluationReport → any engine tick-phase 1–9 input | Evaluation is post-hoc |
| Replay → PolicyEngine / Gateway | Replay never plans |
| Replay → environment_rng | Execution replay uses logged order, not redrawn shuffle |
| Experiment condition fields → ledger stream derivation | Matched seeds |
| Topology draw count → placement / environment streams | Isolated initialization; default placement is RNG-free |

---

## 7. Replay data flow (three operations)

Do not describe replay as “the engine’s phases 4–8.” See `ARCHITECTURE.md` §9.

### 7.1 Event/state reconstruction (supported)

```
events.jsonl + behavior.jsonl + manifests
  → timeline of Perception, ActionProposal, ActionResult, BehavioralSnapshot
```

No RNG. No adapter mutation. Expected payload match with the original records.

### 7.2 Deterministic execution replay (supported, limited)

```
logged state_snapshot + logged ActionProposal + logged execution_order
  → restore adapter
  → Validation → ActionExecution → Outcome
  → isolated store_memories → observe → emit_metrics
  → write runs/<run>/replay/ only
```

**Does not** redraw `environment_rng`, call policy, call gateway, or run `step_world`. Endogenous world evolution is recovered from the **next** tick’s logged snapshot (reconstruction) rather than by re-simulating phase 9.

### 7.3 Stochastic experiment reproduction (new run, not ReplayEngine)

```
same run_seed + same configs + MockLLM
  → full engine causal chain including planning
```

This is a second live run (Phase 8 double-seed smoke), not replay.

### 7.4 What must not flow

Same table as §6, plus: ReplayEngine → `environment_rng` draws.

---

## 8. Matched-seed data flow (across runs, not ticks)

```
shared run_seed
  → ledger.derive(run_seed, stream_name)     # ignores memory/policy/topology
  → environment_rng / agent_initialization_rng / ...
  → identical environmental realizations for control vs treatment
  → each run writes its own evaluation.json (run-level scalar)
  → compute_matched_seed_contrasts(control_by_seed, treatment_by_seed) → Δs
```

If stream seeds ever incorporated condition parameters, this contrast would be invalid. That is a data-flow bug, not a style issue.
