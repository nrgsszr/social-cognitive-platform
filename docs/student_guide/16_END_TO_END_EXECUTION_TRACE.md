# 16 — End-to-End Execution Trace

This chapter connects every earlier chapter into **one concrete walkthrough**.

We will follow a small run:

| Setting | Value |
|---------|-------|
| `run_seed` | `42` |
| Agents | `agent_0`, `agent_1`, `agent_2` (imagine `population_size=3`) |
| Ticks | `0` and `1` (`max_ticks=2`) |
| Topology | `complete` |
| Environment | `GraphWorldAdapter` (what the controller actually wires) |
| Memory | `FifoMemoryEngine` |
| Policy | `MockLLMPolicy` (or `Level0BaselinePolicy` — noted where it differs) |
| Mode | `measurement` |

> **Teaching note:** Default smoke YAML uses 5 agents and 10 ticks. We shrink the numbers so you can follow the causal chain. Class names and call order match production code.

---

## 1. CLI

You type (from repo root):

```bash
python run_simulation.py \
  --simulation-config configs/default_simulation.yaml \
  --experiment-config configs/default_experiment.yaml
```

`run_simulation.py` → `main()` → `build_parser()` → `ExperimentController.from_yaml(...)`.

The CLI does **not** call the engine, ledger, or student modules itself.

---

## 2. Config parsing

`ExperimentController.from_yaml` calls:

- `load_simulation_config(path)` → `SimulationConfig`
- `load_experiment_config(path)` → `ExperimentConfig`

YAML becomes **frozen** Pydantic models. Invalid fields raise `ValidationError` immediately.

Relevant fields for our story:

- `max_ticks`, `max_concurrency`, `timeout_seconds`, `execution_mode`
- `memory_type`, `policy_type`, `topology`, `population_size`, `run_seeds`

See [04_CONFIG_AND_SCHEMAS.md](04_CONFIG_AND_SCHEMAS.md).

---

## 3. Controller start

`ExperimentController.run()`:

1. `_apply_ethics_gate()` — empty demographics → OK without approval
2. For each `run_seed` in `run_seeds` (here only `42`): `_run_one_seed(42)`

See [15_CONTROLLER_AND_CLI.md](15_CONTROLLER_AND_CLI.md).

---

## 4. Run directory + identity

`_allocate_run_directory()` creates:

```text
runs/20260910T123456Z_default_smoke/
```

`run_id` equals that directory name stem pattern: `{UTC stamp}_{experiment_id}`.

If the path already exists in the same UTC second, the controller waits for the next second (collision safety). The seed is **not** appended to `run_id`.

---

## 5. Ledger (RNG streams)

```python
stream_seeds = derive_all(42)
environment_rng = derive(42, "environment_rng")
init_rng = derive(42, "agent_initialization_rng")
mock_llm_parent_seed = derive_stream_seed(42, "mock_llm_rng")
```

Four parent seeds are recorded in `run_manifest.json`:

- `environment_rng`
- `conflict_resolution_rng` (**reserved unused** in MVP)
- `agent_initialization_rng`
- `mock_llm_rng`

Derivation ignores memory/policy/topology/population — same seed always yields the same stream seeds.

See [05_RNG_AND_DETERMINISM.md](05_RNG_AND_DETERMINISM.md).

---

## 6. Manifests (provenance)

Controller writes:

1. `experiment_manifest.json` — both configs + `condition_key()`
2. `run_manifest.json` — seed, stream seeds, git SHA, lockfile hash, model pins, `ended_at_utc=None` for now

Also computes:

- `compute_lockfile_sha256(repo_root)`
- `compute_prompt_template_sha256(repo_root, prompt_version)`
- `resolve_git_sha(repo_root)`

---

## 7. Topology + environment

```text
agent_ids = ["agent_0", "agent_1", "agent_2"]
topology = CompleteGraphTopology(agent_ids, init_rng, topology_params)
environment = GraphWorldAdapter(topology)
environment.initialize(agent_ids, environment_rng)
```

For **complete** topology, construction burns **zero** initialization RNG draws.

MVP placement is **deterministic and RNG-free**: sorted agents map onto node indices; positions look like `(node_id, 0)`.

Every agent can see every other agent as a neighbor (complete graph).

See [07_ENVIRONMENTS_AND_TOPOLOGY.md](07_ENVIRONMENTS_AND_TOPOLOGY.md).

---

## 8. Gateway + modules wiring

```text
memory = FifoMemoryEngine(capacity=fifo_memory_capacity)
gateway = LLMGateway.from_configs(..., mock_llm_parent_seed=..., run_seed=42)
# measurement mode must keep cache disabled
policy = MockLLMPolicy(gateway, run_id=run_id, model_id=..., prompt_version=...)
observer = DefaultBehaviorObserver()
sim_logger = SimulationLogger(run_dir, logging_config)
metrics = JsonlMetricsEmitter(sim_logger)
engine = SimulationEngine(... environment_rng=environment_rng ...)
```

If `policy_type` were `level0_baseline`, `_build_policy` would construct `Level0BaselinePolicy()` with **no** gateway use.

See [09](09_MEMORY_MODULES.md)–[12](12_GATEWAY_AND_MOCK_LLM.md).

---

## 9. Engine tick 0 — overview

`engine.run()` → `asyncio.run(_arun())` → `_run_tick(0)`.

```mermaid
sequenceDiagram
  participant E as SimulationEngine
  participant A as GraphWorldAdapter
  participant M as FifoMemoryEngine
  participant P as PolicyEngine
  participant O as DefaultBehaviorObserver
  participant L as SimulationLogger
  E->>A: collect_perceptions(0)
  E->>M: retrieve (each agent)
  E->>P: propose (concurrent, bounded)
  E->>A: validate_action (each)
  E->>A: execute_actions (shuffled order)
  E->>M: store ExperienceRecord
  E->>O: observe → BehavioralSnapshot
  E->>L: write_behavior_snapshot
  E->>L: metrics_emitted
  E->>A: step_world(0)
```

---

## 10. Phase 1 — collect perceptions

`environment.collect_perceptions(0)` returns a `Perception` per agent:

- `agent_id`, `tick=0`, `position=(node, 0)`
- `visible_agent_ids` = other agents (complete)
- possibly empty `events` list at start

Engine logs `PerceptionCollectedLog` lines into `events.jsonl` via `SimulationLogger.log_engine_record`.

Logger assigns Causal Trace IDs like:

```text
{run_id}:0:collect_perceptions:agent_0:0
```

---

## 11. Phase 2 — retrieve memories

For each agent (sorted):

```text
memory.retrieve(agent_id, perception, 0) -> MemoryContext
```

Tick 0 FIFO buffers are empty → `retrieved_records=[]`.

Logs: `memory_retrieved`.

---

## 12. Phase 3 — plan actions

`_plan_actions` runs under:

- `asyncio.Semaphore(max_concurrency)`
- `ThreadPoolExecutor`
- per-agent deadline = `timeout_seconds` (capacity wait **plus** sync `propose`)

For each agent, worker calls:

```text
policy.propose(agent_id, perception, memory_context, tick=0)
```

### If MockLLMPolicy

1. Build prompt string
2. `LLMRequest(...)`
3. `gateway.complete` (async; `MockLLMPolicy` waits for it with a private local sync→async bridge — not a public student API)
4. `MockLLMProvider` draws from a **request-identity** child RNG (not call order)
5. CostGate may append/rewrite `cost_logs.csv`
6. Parse text → `WaitAction` / `SpeakAction` / `MoveAction`

### If Level0BaselinePolicy

Always builds wait/speak/move candidates and selects **wait** (highest local score).

### On failure / timeout

Engine synthesizes:

- `WaitAction`
- `action_origin="fallback"`
- planning `FailureReason` (often `LLM_TIMEOUT`)

Logs: `action_proposed`; plus `fallback_triggered` if fallback.

Late worker results are **discarded**; the physical concurrency slot may stay occupied until the worker finishes (Option A).

See [08_SIMULATION_ENGINE.md](08_SIMULATION_ENGINE.md).

---

## 13. Phase 4 — validate

For each proposal:

```text
environment.validate_action(proposal, agent_state) -> ValidationDecision
```

(The engine loads states via `get_agent_states()` and passes each agent’s state.)

Examples:

- `WaitAction` → accepted
- Non-adjacent move on a non-complete topology → `ENVIRONMENT_REJECTION`
- On complete graph, most neighbor moves are adjacency-legal; occupancy conflicts appear later at execute

Logs: `action_validated`.

---

## 14. Phase 5 — execute

1. Snapshot agent states → log `state_snapshot`
2. Shuffle agent ids with **`environment_rng`** → log `execution_order`
3. `environment.execute_actions(pending, tick=0)` sequentially in that order
4. Occupancy: first arrival wins; loser may get `EXECUTION_CONFLICT`
5. Build `ActionResult` per agent (intent vs execution cut)

Logs: `action_executed`.

`conflict_resolution_rng` is **not** used here.

---

## 15. Phase 6 — store memories

For each agent:

```text
ExperienceRecord(perception + proposal + result)
memory.store(record)
```

FIFO appends to that agent’s deque.

Logs: `memory_stored`.

---

## 16. Phase 7 — observe behavior

```text
snapshot = observer.observe(run_id, perception, proposal, result)
```

`DefaultBehaviorObserver` sets:

- `included_in_drift_calculation = False` if origin is fallback
- `metrics["is_cooperative"]` only for included successful executed speaks
- `metrics["used_fallback"]`

Engine (not observer) writes each snapshot to `behavior.jsonl`.

There is **no** `behavior_observed` line in `events.jsonl`.

---

## 17. Phases 8–9 — metrics + step world

- `JsonlMetricsEmitter.emit` → logger writes `metrics_emitted` (phase timings include `duration_ms`)
- `environment.step_world(0)` → often appends `TickNotificationEvent`; log `world_stepped`

World state is now ready for tick 1.

---

## 18. Tick 1 (what changes)

Same 9 phases, but:

- Perceptions may include tick-notification events from phase 9 of tick 0
- FIFO `retrieve` may return tick-0 experiences
- MockLLM prompts include `memory_n > 0`
- Level-0 still tends to choose wait (local scores unchanged)
- Execution shuffle continues consuming `environment_rng` (order depends on prior draws)

---

## 19. After the last tick — evaluation

Controller calls:

```text
write_evaluation(run_dir, experiment_id=..., run_seed=42, n_agents=..., n_ticks=..., run_id=...)
```

`macro_eval`:

1. Loads `behavior.jsonl`
2. Computes cooperation / drift with inclusion rules
3. Writes **only** `evaluation.json`

Then controller patches `run_manifest.json` with `ended_at_utc`.

See [13_EVALUATION.md](13_EVALUATION.md).

---

## 20. Final artifact set (typical)

```text
runs/<run_id>/
  experiment_manifest.json
  run_manifest.json
  events.jsonl
  behavior.jsonl
  evaluation.json
  cost_logs.csv          # if MockLLM path recorded costs
  ethics_audit.json      # only if demographics approval recorded
```

Writers are exclusive — see [06_LOGGING_AND_ARTIFACTS.md](06_LOGGING_AND_ARTIFACTS.md).

---

## 21. Optional replay (later analysis)

Someone may run:

```text
ReplayEngine(run_dir).reconstruct()
ReplayEngine(run_dir).run_execution_replay(...)
```

Replay:

- reads original logs
- restores snapshots
- re-applies **logged** proposals in **logged** order
- does **not** call `PolicyEngine` or gateway
- does **not** redraw shuffle
- does **not** call `step_world`
- writes under `replay/` only; originals stay byte-stable

Stochastic “try again with a live LLM” is a **new seeded run**, not replay.

See [14_REPLAY.md](14_REPLAY.md).

---

## Relationship summary (memorize)

```text
CLI → Controller → (ledger, ethics, manifests, factories)
                 → SimulationEngine
                      → EnvironmentAdapter
                      → MemoryEngine
                      → PolicyEngine  ──(optional)──► LLMGateway → CostGate
                      → BehaviorObserver
                      → SimulationLogger
                 → macro_eval.write_evaluation
ReplayEngine → logged artifacts + engine.run_execution_replay (no policy)
```

Next: [17_HOW_TO_ADD_A_NEW_MODULE.md](17_HOW_TO_ADD_A_NEW_MODULE.md).
