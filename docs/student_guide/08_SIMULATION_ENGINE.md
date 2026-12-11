# 08 — Simulation Engine

This is the deepest platform chapter. The **SimulationEngine** is the laboratory kernel: each tick it runs **nine fixed phases** in order, logs what happened, and never “thinks” for the agents itself.

You should already know configs/schemas ([04](04_CONFIG_AND_SCHEMAS.md)), RNG ownership ([05](05_RNG_AND_DETERMINISM.md)), logging ownership ([06](06_LOGGING_AND_ARTIFACTS.md)), and adapters ([07](07_ENVIRONMENTS_AND_TOPOLOGY.md)).

---

## What the engine is (and is not)

| The engine **does** | The engine **does not** |
|---------------------|-------------------------|
| Run ticks `0 .. max_ticks-1` | Evaluate (`evaluation.json`) |
| Call protocols + `EnvironmentAdapter` | Write manifests |
| Write `events.jsonl` / `behavior.jsonl` via logger | Write `cost_logs.csv` |
| Shuffle execution order with `environment_rng` | Import concrete adapters or the gateway |
| Apply planning fallbacks | Physically kill hung synchronous `propose` calls |

> **DO NOT MODIFY WITHOUT SUPERVISOR / CONTRACT CHANGE**  
> Phase order, Option A planning semantics, artifact boundaries, and “no concrete adapter/gateway imports” are frozen.

> **SAFE TO MODIFY AS A STUDENT**  
> Implement modules behind protocols (`MemoryEngine`, `PolicyEngine`, `BehaviorObserver`). Do not edit `src/core/engine.py` for coursework unless your supervisor explicitly assigns a platform change.

```mermaid
flowchart TB
  subgraph Engine["SimulationEngine.run()"]
    T0[tick 0]
    T1[tick 1]
    Tn[tick max_ticks-1]
    T0 --> T1 --> Tn
  end
  Engine --> ENV[EnvironmentAdapter]
  Engine --> MEM[MemoryEngine]
  Engine --> POL[PolicyEngine]
  Engine --> OBS[BehaviorObserver]
  Engine --> MET[MetricsEmitter]
  Engine --> LOG[SimulationLogger]
```

---

## Constructor

```python
SimulationEngine(
    *,
    run_id: str,
    run_dir: str | Path,
    config: SimulationConfig,
    environment: EnvironmentAdapter,
    memory: MemoryEngine,
    policy: PolicyEngine,
    observer: BehaviorObserver,
    metrics: MetricsEmitter,
    environment_rng: random.Random,
    logger: SimulationLogger | None = None,  # optional; created if omitted
)
```

| Kwarg | Role |
|-------|------|
| `run_id` | Identity stamped into logs / snapshots |
| `run_dir` | Directory for JSONL files |
| `config` | `max_ticks`, concurrency, timeout, logging nested config, … |
| `environment` | World port |
| `memory` / `policy` / `observer` / `metrics` | Injected cognition / instruments |
| `environment_rng` | Stream used for execution-order shuffle |
| `logger` | Optional pre-built logger (replay may pass one) |

---

## Entry points

### `run() -> None`

**Problem solved:** Execute a full live simulation for this wired kernel.

**Steps:**

1. Call `asyncio.run(self._arun())`.
2. `_arun` creates run-scoped planning semaphore + `ThreadPoolExecutor`.
3. For `tick in range(config.max_ticks)`: `await _run_tick(tick)`.
4. Shutdown executor with `wait=False` (Option A: do not drain hung workers).

**Returns:** nothing.

**Side effects:** mutates environment/memory; appends JSONL; may leave hung propose threads occupying slots until process end.

**Does not:** evaluate, write manifests, write cost CSV.

### `run_execution_replay(ticks) -> None`

Deterministic replay of validate→execute→store→observe→emit using `ExecutionReplayTick` inputs.

**Does not:** call policy, call gateway, redraw shuffle from `environment_rng`, or run `step_world`.

See [14_REPLAY.md](14_REPLAY.md).

### `ExecutionReplayTick` fields

`tick`, `perceptions`, `proposals`, `origins`, `planning_failures`, `execution_order`, `pre_states`, optional `original_causal_ids`.

### `JsonlMetricsEmitter`

Implements `MetricsEmitter` by calling `logger.log_engine_record(MetricsEmittedLog(...))`.

It must **not** open `events.jsonl` itself.

---

## The nine phases

Each live tick runs phases in this exact order:

```text
1 collect_perceptions
2 retrieve_memories
3 plan_actions
4 validate_actions
5 execute_actions
6 store_memories
7 observe_behavior
8 emit_metrics
9 step_world
```

```mermaid
flowchart LR
  P1[1 collect] --> P2[2 memory]
  P2 --> P3[3 plan]
  P3 --> P4[4 validate]
  P4 --> P5[5 execute]
  P5 --> P6[6 store]
  P6 --> P7[7 observe]
  P7 --> P8[8 metrics]
  P8 --> P9[9 step_world]
```

### Phase table

| # | Phase | Module | Main ops | Outputs / logs | RNG | Typical failures |
|---|-------|--------|----------|----------------|-----|------------------|
| 1 | `collect_perceptions` | adapter | `collect_perceptions(tick)` | `perception_collected` per agent | none | adapter errors |
| 2 | `retrieve_memories` | `MemoryEngine` | `retrieve(...)` per sorted agent | `memory_retrieved` | none (MVP) | memory bugs |
| 3 | `plan_actions` | `PolicyEngine` or fallback | concurrent `propose` under Option A | `action_proposed`; `fallback_triggered` if fallback | policy/LLM via gateway streams, not `environment_rng` | timeout / schema / rate / provider → fallback wait |
| 4 | `validate_actions` | adapter | `validate_action` per agent | `action_validated` | none | logged rejections; execute still authoritative |
| 5 | `execute_actions` | adapter + engine shuffle | shuffle order; snapshot; `execute_actions` | `execution_order`, `state_snapshot`, `action_executed` | **`environment_rng.shuffle`** | env rejection / conflict |
| 6 | `store_memories` | `MemoryEngine` | build `ExperienceRecord`; `store` | `memory_stored` | none | memory bugs |
| 7 | `observe_behavior` | observer + engine write | `observe(...)`; append snapshot | **`behavior.jsonl` only** — no `behavior_observed` event in MVP | none | observer bugs |
| 8 | `emit_metrics` | `MetricsEmitter` | emit phase `duration_ms` payloads | `metrics_emitted` via logger | none | — |
| 9 | `step_world` | adapter | `step_world(tick)` | `world_stepped` | adapter may use stored env RNG if applicable | adapter errors |

Agent iteration order for most phases uses **`sorted` agent ids** from perceptions. Execution order is a **shuffled** list (logged).

---

## Planning Option A (read carefully)

Frozen supervisor rule for MVP planning concurrency.

### Machinery

- Run-scoped `asyncio.Semaphore(max_concurrency)`
- Run-scoped `ThreadPoolExecutor(max_workers=max_concurrency)`
- Per-agent deadline: `timeout_seconds`

### What `timeout_seconds` covers

It is a **per-agent planning decision deadline** covering:

1. Waiting for a free concurrency slot, **and**
2. Running synchronous `PolicyEngine.propose` in a worker thread.

It does **not** guarantee that arbitrary synchronous Python is physically killed.

### On timeout / planning failure

Engine commits:

- `WaitAction(agent_id=...)`
- `action_origin="fallback"`
- planning `FailureReason` (timeout → `LLM_TIMEOUT`; see classifier below)

Then **continues phases 4–9** without draining hung workers.

### Late propose

If `propose` was already running when the deadline fired:

- The eventual proposal is **discarded permanently**.
- It must not mutate the committed fallback or prior artifacts.
- The concurrency **slot is released when the worker finishes**.
- A permanently hung call may **permanently occupy** a slot for the rest of the run.

### Capacity wait timeout

If the deadline expires while waiting for the semaphore:

- Engine **never submits** `propose`.
- Immediate fallback wait + `LLM_TIMEOUT`.

### Fallback policy config

`FallbackPolicyConfig` currently always maps failures to **wait**. The engine’s committed fallback action is `WaitAction`.

### `classify_planning_failure(exc) -> FailureReason`

| Exception / name | Mapped reason |
|------------------|---------------|
| `asyncio.TimeoutError`, `TimeoutError` | `LLM_TIMEOUT` |
| `PlanningSchemaError`, Pydantic `ValidationError` | `SCHEMA_ERROR` |
| `PlanningRateLimitError` / name `RateLimitError` | `RATE_LIMIT` |
| `PlanningProviderError` / names `ProviderError`, `ModelNotAllowedError`, `CostBudgetExceededError` | `PROVIDER_ERROR` |
| name `LLMTimeoutError` | `LLM_TIMEOUT` |
| anything else at the planning boundary | `PROVIDER_ERROR` |

### Pseudocode — `_plan_actions`

```text
flush deferred slot releases

async def one(agent_id):
    deadline = now + timeout_seconds
    if time left <= 0:
        return fallback Wait + LLM_TIMEOUT

    try acquire semaphore until deadline
    except timeout:
        return fallback Wait + LLM_TIMEOUT   # never submit

    if time left <= 0:
        release semaphore
        return fallback Wait + LLM_TIMEOUT

    future = executor.submit(policy.propose, agent_id, perception, memory, tick)
    try:
        raw = await wait_for(future, time left)
        proposal = coerce_to_ActionProposal(raw)  # may raise schema error
        release semaphore
        return proposal, origin=policy, failure=None
    except Exception as exc:
        reason = classify_planning_failure(exc)
        if future done:
            release semaphore
        else:
            on future done: discard result + release semaphore
        return Wait, origin=fallback, failure=reason

gather one(agent) for all agents in agent_ids order
# intentionally NO drain of timed-out workers
log action_proposed (+ fallback_triggered when fallback)
return proposals, origins, planning_failures
```

```mermaid
sequenceDiagram
  participant E as Engine
  participant Sem as Semaphore
  participant Pool as ThreadPool
  participant P as Policy.propose
  E->>Sem: acquire (counts toward deadline)
  alt deadline while waiting
    E-->>E: Wait fallback LLM_TIMEOUT (no submit)
  else acquired
    E->>Pool: submit propose
    Pool->>P: run sync
    alt finishes in time
      P-->>E: ActionProposal
      E->>Sem: release
    else deadline during propose
      E-->>E: commit Wait fallback
      Note over Pool,P: thread may still run
      P-->>E: late result discarded
      E->>Sem: release when done
    end
  end
```

---

## Execution order and conflicts

```text
order = list(sorted_agent_ids)
environment_rng.shuffle(order)
log execution_order
pre_states = environment.snapshot_state()
log state_snapshot
pending = [PendingExecution(...)] in shuffled order
results = environment.execute_actions(pending, tick)
log action_executed per agent in that order
```

`conflict_resolution_rng` is **not** used here (reserved unused in MVP). First arrival in the shuffled sequence wins occupancy conflicts inside the adapter.

---

## Pseudocode — one tick + run loop

```text
async def _arun():
    semaphore = Semaphore(max_concurrency)
    executor = ThreadPoolExecutor(max_workers=max_concurrency)
    try:
        for tick in range(max_ticks):
            await _run_tick(tick)
    finally:
        executor.shutdown(wait=False)

async def _run_tick(tick):
    perceptions = collect_perceptions(tick)           # log perception_collected
    agent_ids = sorted(perceptions.keys())
    memories = retrieve_memories(tick, agent_ids, perceptions)
    proposals, origins, failures = await plan_actions(...)
    validate_actions(tick, agent_ids, proposals)      # logged; execute re-checks
    results = execute_actions(...)                    # shuffle + adapter
    store_memories(...)
    observe_behavior(...)                             # observer + behavior.jsonl
    emit_metrics(phase_durations)                     # metrics_emitted
    step_world(tick)                                  # world_stepped
```

---

## Worked example: three agents, one tick

Assume agents `agent_0`, `agent_1`, `agent_2`, `max_concurrency=2`, all policies return quickly, no conflicts.

```mermaid
sequenceDiagram
  participant Eng as Engine
  participant Env as Adapter
  participant Mem as Memory
  participant Pol as Policy
  participant Obs as Observer
  participant Log as Logger

  Note over Eng: tick = 0
  Eng->>Env: collect_perceptions(0)
  Env-->>Eng: {agent_0, agent_1, agent_2}
  Eng->>Log: perception_collected ×3

  loop agent_0..agent_2 sorted
    Eng->>Mem: retrieve
    Eng->>Log: memory_retrieved
  end

  par planning under semaphore
    Eng->>Pol: propose(agent_0)
    Eng->>Pol: propose(agent_1)
  and
    Eng->>Pol: propose(agent_2) when a slot frees
  end
  Eng->>Log: action_proposed ×3

  loop sorted agents
    Eng->>Env: validate_action
    Eng->>Log: action_validated
  end

  Eng->>Eng: environment_rng.shuffle(order)
  Eng->>Log: execution_order + state_snapshot
  Eng->>Env: execute_actions(pending in order)
  Eng->>Log: action_executed ×3

  loop sorted agents
    Eng->>Mem: store ExperienceRecord
    Eng->>Log: memory_stored
    Eng->>Obs: observe(...)
    Eng->>Log: write_behavior_snapshot
  end

  Eng->>Log: metrics_emitted (durations)
  Eng->>Env: step_world(0)
  Eng->>Log: world_stepped
```

**Story in words:**

1. Adapter builds three perceptions (positions, visible neighbors, pending events).
2. Memory returns three `MemoryContext` objects (possibly empty on tick 0).
3. At most two `propose` calls run at once; the third waits for a slot — all still under each agent’s deadline.
4. Validation logs accept/reject; execution applies the shuffled order and produces `ActionResult`s.
5. Each agent stores an `ExperienceRecord` and gets a `BehavioralSnapshot` appended to `behavior.jsonl`.
6. Metrics record phase durations; world emits a tick notification (grid/graph adapters).

If `agent_1` timed out in planning, logs would show `action_proposed` with `WaitAction` plus `fallback_triggered` / `LLM_TIMEOUT`, and the observer snapshot would set `included_in_drift_calculation=False`.

---

## Important helpers

### `_coerce_proposal(agent_id, raw) -> ActionProposal`

Validates policy output with a Pydantic `TypeAdapter[ActionProposal]` and checks `proposal.agent_id == agent_id`. Failures become `PlanningSchemaError` → fallback `SCHEMA_ERROR`.

### Replay helpers

`_execute_actions_replay` uses the **logged** order and may `preserve_causal_identity` on order/snapshot/executed records. It never calls `environment_rng.shuffle`.

---

## Hard “must not” list (engine module)

The engine must **not**:

1. Call evaluation / write `evaluation.json`
2. Write `experiment_manifest.json` / `run_manifest.json`
3. Write `cost_logs.csv`
4. Import concrete adapters (`GridWorldAdapter`, `GraphWorldAdapter`, …) or the gateway
5. Attempt to kill a synchronous `propose` mid-execution
6. Emit MVP `behavior_observed` into `events.jsonl` (behavior goes to `behavior.jsonl`)
7. Consume `conflict_resolution_rng`

---

## How students should interact with the engine

| Role | Interaction |
|------|-------------|
| Memory student | Implement `retrieve` / `store`; engine calls you in phases 2 and 6 |
| Planning student | Implement `propose`; respect timeout reality; return valid `ActionProposal` |
| Behavior student | Implement `observe`; return snapshots; **no file I/O** |
| Evaluation student | Read artifacts **after** runs; do not patch the engine to score mid-tick |

Wiring is done by the controller ([15_CONTROLLER_AND_CLI.md](15_CONTROLLER_AND_CLI.md)). End-to-end narrative: [16_END_TO_END_EXECUTION_TRACE.md](16_END_TO_END_EXECUTION_TRACE.md).

---

## Tiny construction sketch (tests / doubles)

```python
# Conceptual — use real test doubles from tests/, not invented APIs
engine = SimulationEngine(
    run_id="demo",
    run_dir="runs/_demo",
    config=sim_config,
    environment=adapter,
    memory=memory,
    policy=policy,
    observer=observer,
    metrics=JsonlMetricsEmitter(logger),
    environment_rng=derive(42, "environment_rng"),
)
engine.run()
```

---

## Student checklist

1. Name the nine phases in order.
2. Explain Option A: what happens on timeout, and what happens to a late `propose`.
3. Which RNG shuffles execution order?
4. Why does observe not write `events.jsonl` itself?
5. What does `run_execution_replay` refuse to do?

**Previous:** [07_ENVIRONMENTS_AND_TOPOLOGY.md](07_ENVIRONMENTS_AND_TOPOLOGY.md)  
**Next (student modules):** [09_MEMORY_MODULES.md](09_MEMORY_MODULES.md)
