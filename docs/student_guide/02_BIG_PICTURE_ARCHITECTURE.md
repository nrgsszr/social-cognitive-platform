# 02 — Big-Picture Architecture

This chapter explains the laboratory at three levels of detail.

If a term is unfamiliar, peek at [19_GLOSSARY.md](19_GLOSSARY.md) or [01_PYTHON_CONCEPTS_YOU_NEED.md](01_PYTHON_CONCEPTS_YOU_NEED.md).

---

## Level 1 — The simplest story

```text
Configuration (YAML → typed config objects via Pydantic — see chapter 01)
        ↓
Controller (wires objects, ethics, manifests)
        ↓
Engine (9-phase tick loop for one seed)
        ↓
Student modules + Environment adapter
        ↓
Logs / artifacts
        ↓
Evaluation  and/or  Replay
```

Mermaid version:

```mermaid
flowchart TD
  CFG[YAML configs] --> CTRL[ExperimentController]
  CTRL --> ENG[SimulationEngine]
  ENG --> ENV[EnvironmentAdapter]
  ENG --> MEM[MemoryEngine]
  ENG --> POL[PolicyEngine]
  ENG --> OBS[BehaviorObserver]
  ENG --> LOG[events.jsonl / behavior.jsonl]
  CTRL --> EVAL[macro_eval → evaluation.json]
  LOG --> EVAL
  LOG --> REP[ReplayEngine]
```

**Remember:**

- The **engine** runs science dynamics for one run directory.
- The **controller** books the room and files paperwork (wiring + provenance).
- **Evaluation** grades after class.
- **Replay** watches the recording; it does not invent a new live lecture.

---

## Level 2 — Major modules and relationships

```mermaid
flowchart TB
  CLI[run_simulation.py] --> CTRL[ExperimentController]
  CTRL --> ETH[EthicsAuditGate]
  CTRL --> LED[ledger.derive_*]
  CTRL --> TOP[TopologyEngine]
  CTRL --> ADP[GraphWorldAdapter]
  CTRL --> MEM[Memory factory]
  CTRL --> GW[LLMGateway]
  CTRL --> POL[Policy factory]
  CTRL --> OBS[DefaultBehaviorObserver]
  CTRL --> ENG[SimulationEngine]
  CTRL --> EVAL[write_evaluation]

  ENG --> ADP
  ENG --> MEM
  ENG --> POL
  ENG --> OBS
  ENG --> LOG[SimulationLogger]
  POL -.->|MockLLMPolicy only| GW
  GW --> COST[CostGate → cost_logs.csv]
```

### Platform vs student planes

| Plane | Examples | Who owns scientifically? |
|-------|----------|---------------------------|
| Laboratory platform | engine, controller, CLI, ledger, logger, gateway, ethics, adapters, replay, manifests | Platform (shared lab) |
| Student research modules | memory, planning implementations, observer/drift, evaluation metrics | Students 1–4 |

Important correction from freeze docs:

> Engine / controller / replay are **platform**, even if Student 4 *uses* them. Student 4 research software is primarily `modules/evaluation/**`.

### Formal causal chain (scientific invariant)

Each tick, data moves in this order (see `docs/DATA_FLOW.md`):

```text
World State
  → Perception
  → Memory Retrieval
  → Policy
  → ActionProposal
  → Validation
  → ActionExecution
  → Outcome (ActionResult)
  → Behavioral Observation
```

Engine phase numbers (1–9) implement and instrument this chain. Implementation “Phase 8” in the project plan means **controller/CLI**, not engine phase 8. Do not confuse the two numbering systems.

---

## Level 3 — Dependency direction (why some imports are forbidden)

Layers may depend **downward only**:

| Layer | Name | Location | May depend on | Must not depend on |
|-------|------|----------|---------------|--------------------|
| L0 | Contracts | `schemas`, `config`, `protocols` | Pydantic, stdlib | Everything else |
| L1 | Infrastructure | ledger, gateway, ethics, logger | L0 | Engine, modules, adapters |
| L2 | Environment | `environments/` | L0, ledger | Memory, policy, observer, gateway, evaluation |
| L3 | Engine kernel | `core/engine.py` | L0, logger/ledger streams, `EnvironmentAdapter` protocol | Concrete grid/graph, student concretes, evaluation, replay, controller, CLI |
| L4 | Cognition | memory, planning | L0, gateway (planning only) | Environment, engine internals, observer, evaluation |
| L5 | Observation | behavior observer | L0 schemas | Gateway, environment, engine, file I/O |
| L6 | Evaluation / replay | `modules/evaluation`, `modules/replay` | Artifacts + protocols | Live cognition path |
| L7 | Composition edge | controller, CLI | L0–L6 as **wiring** | Must not sit inside the tick loop |

```mermaid
flowchart BT
  L0[L0 Contracts]
  L1[L1 Infrastructure]
  L2[L2 Environment]
  L3[L3 Engine]
  L4[L4 Cognition]
  L5[L5 Observer]
  L6[L6 Eval/Replay]
  L7[L7 Controller/CLI]
  L1 --> L0
  L2 --> L0
  L3 --> L0
  L4 --> L0
  L5 --> L0
  L6 --> L0
  L7 --> L0
```

### Hard rules (memorize these)

1. Engine is **cognition-blind** and **environment-agnostic**.
2. Cognition is **environment-blind**.
3. Observer is **non-interventionist**.
4. Evaluation is **post-hoc**.
5. Replay is **planning-blind** and **gateway-blind**.

Import-boundary tests (`tests/test_import_graph.py`, parts of `test_contracts.py` / `test_modules.py`) enforce many of these rules with AST checks.

---

## Contracts, ports, adapters, gateway, composition root

### Contract

A **contract** is a frozen agreement about data shape and allowed behavior (schemas, protocols, ownership tables, phase order).

If you “make tests pass” by bypassing a contract, the change is still invalid scientifically.

### Port / interface

A **port** is an abstract interface the kernel depends on. In this codebase, ports are mainly `typing.Protocol` classes.

Examples: `MemoryEngine`, `PolicyEngine`, `EnvironmentAdapter`.

### Adapter

An **adapter** is a concrete implementation of a port for a particular technology/world.

Examples: `GridWorldAdapter`, `GraphWorldAdapter`.

Note: the production controller currently wires **`GraphWorldAdapter`** with a topology from `TOPOLOGY_BY_NAME`. Grid and `MockEnvironment` remain valid adapters for tests and alternate wiring.

### Gateway

The **LLM gateway** (`LLMGateway`) is the only approved door to model calls, cost accounting, retries, and caching rules.

Policies may use it. The engine must **not** call the gateway directly. Replay must **not** call it.

### Composition root

The **composition root** is the place that constructs the object graph.

- Production: `ExperimentController`
- Many tests: helpers in test files + `tests/doubles.py`

Only composition roots should import both sides of a boundary (e.g., concrete adapter + concrete policy).

---

## Artifact ownership (preview)

Only one module may write each artifact. Dual-write corrupts provenance.

| Artifact | Writer |
|----------|--------|
| `events.jsonl` | Engine via `SimulationLogger` |
| `behavior.jsonl` | Engine (observer only *returns* snapshots) |
| `evaluation.json` | `macro_eval.write_evaluation` |
| `cost_logs.csv` | Gateway / `CostGate` |
| `ethics_audit.json` | `EthicsAuditGate` |
| manifests | `ExperimentController` |
| `replay/*` | `ReplayEngine` (never overwrites originals) |

Full detail: [06_LOGGING_AND_ARTIFACTS.md](06_LOGGING_AND_ARTIFACTS.md) and `docs/ARTIFACT_OWNERSHIP.md`.

---

## Separation of scientific logic from infrastructure

| Scientific / causal | Infrastructure / provenance |
|---------------------|-----------------------------|
| 9-phase tick dynamics | Run directory naming |
| Memory/policy/observer algorithms | Git SHA, lockfile hash |
| Environment physics | Ethics paperwork file |
| Evaluation metrics | CLI argument parsing |
| RNG stream *use* | Manifest recording of stream seeds |

Ledger **computes** stream seeds; controller **records** them. Engine **consumes** `environment_rng` for execution shuffle; it does not write manifests.

---

## Student safety labels

> **SAFE TO MODIFY AS A STUDENT**  
> Implementations behind `MemoryEngine` / `PolicyEngine` / `BehaviorObserver` / evaluation helpers, plus their tests — as long as Protocols, RNG ownership, and artifact rules stay intact.

> **DO NOT MODIFY WITHOUT SUPERVISOR / CONTRACT CHANGE**  
> Layer imports, phase order, schema taxonomy, exclusive writers, measurement cache rules, replay guarantees, reserved `conflict_resolution_rng` activation.

Next: [03_REPOSITORY_TOUR.md](03_REPOSITORY_TOUR.md).
