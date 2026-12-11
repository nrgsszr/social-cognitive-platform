# 07 — Environments and Topology

This chapter covers the **world**: how agents are placed, what they can see, which moves are legal, and how social graphs are built.

**Related chapters:** [04_CONFIG_AND_SCHEMAS.md](04_CONFIG_AND_SCHEMAS.md) · [05_RNG_AND_DETERMINISM.md](05_RNG_AND_DETERMINISM.md) · [08_SIMULATION_ENGINE.md](08_SIMULATION_ENGINE.md)

---

## Big idea

```text
Topology  = who is connected to whom (graph edges)
Adapter   = how the world enforces space, visibility, moves, speaks, conflicts
Engine    = when to ask the adapter (phases) — not how physics works
```

The engine is **cognition-blind** and also mostly **world-rule-blind**: it calls the `EnvironmentAdapter` protocol and logs results.

> **DO NOT MODIFY WITHOUT SUPERVISOR / CONTRACT CHANGE**  
> `EnvironmentAdapter` method signatures, occupancy conflict semantics, topology RNG ownership, and MVP placement rules are frozen.

> **SAFE TO MODIFY AS A STUDENT**  
> Usually **nothing** in adapters/topology for student research roles. If your supervisor assigns an environment extension project, treat it as a contract change, not a silent edit.

---

## `EnvironmentAdapter` protocol

**Home:** `src/environments/base.py` (authoritative; not redefined in `core.protocols`).

| Method | Purpose |
|--------|---------|
| `initialize(agent_ids, ledger_stream_environment)` | Create initial `AgentState` map; store env RNG handle |
| `collect_perceptions(tick)` | Build per-agent `Perception` |
| `validate_action(action, state)` | Return `ValidationDecision` |
| `execute_actions(ordered_actions, tick)` | Apply `PendingExecution` list in order → `ActionResult` map |
| `get_agent_states()` | Current ground-truth states |
| `step_world(tick)` | Advance world bookkeeping → `WorldDelta` |
| `snapshot_state()` | Deep-enough copy for logging / replay |
| `restore_state(states)` | Hydrate from a snapshot (replay) |

```mermaid
flowchart TD
  INIT[initialize] --> CP[collect_perceptions]
  CP --> VA[validate_action]
  VA --> EX[execute_actions]
  EX --> SW[step_world]
  SS[snapshot_state] -.-> EX
  RS[restore_state] -.-> EX
```

---

## Concrete adapters

### `GridWorldAdapter`

**File:** `src/environments/adapters/grid_adapter.py`

Spatial grid world:

| Rule | Detail |
|------|--------|
| Side length | `ceil(sqrt(N))` for `N` agents (`max(1, …)` when N>0) |
| Placement | Sorted agents, **row-major**: index `i` → `(i % side, i // side)` |
| Connectivity | **4-connected**, **no wraparound** |
| Occupancy | If target cell occupied by another agent → `EXECUTION_CONFLICT` |
| `step_world` | Emits `TickNotificationEvent` (among world bookkeeping) |

Placement is **deterministic and RNG-free** in MVP (the `environment_rng` argument is stored for possible world stochasticity; it is not used to shuffle placement).

### `GraphWorldAdapter`

**File:** `src/environments/adapters/graph_adapter.py`

Graph world driven by a `TopologyEngine`:

| Rule | Detail |
|------|--------|
| Position encoding | `(node_id, 0)` — second coordinate must be `0` for moves |
| Nodes | Sorted topology vertex labels; agent index `i` → node index `i` → `(i, 0)` |
| Moves | Must be **topology-adjacent** |
| Occupancy | First arrival in execution order wins; others get `EXECUTION_CONFLICT` |
| Visibility / directed speak | Based on topology adjacency |

### `MockEnvironment`

**File:** `src/environments/mock_env.py`

```text
MockEnvironment = subclass of GridWorldAdapter
```

Same grid behavior; composition-facing name for the default mock world.

### Important wiring note

```text
ExperimentController always wires GraphWorldAdapter (+ a topology),
even though MockEnvironment/GridWorldAdapter exist for tests and defaults.
```

Do not assume the CLI path uses `MockEnvironment` unless you are reading a test that constructs it explicitly.

```mermaid
flowchart LR
  CTRL[ExperimentController] --> TOP[Topology from TOPOLOGY_BY_NAME]
  TOP --> GWA[GraphWorldAdapter]
  GWA --> ENG[SimulationEngine]
  TST[Some tests] --> MOCK[MockEnvironment / GridWorldAdapter]
```

---

## Topologies (`src/environments/topology.py`)

Registry:

```python
TOPOLOGY_BY_NAME = {
    "complete": CompleteGraphTopology,
    "ring_lattice": RingLatticeTopology,
    "erdos_renyi": ErdosRenyiTopology,
    "small_world": SmallWorldTopology,
}
```

Each constructor takes `(agent_ids, rng, params: TopologyParams)` and exposes `get_adjacency_list()`.

| Name | RNG draws | Params used | Behavior |
|------|-----------|-------------|----------|
| `complete` | **0** | ignored | Every pair adjacent |
| `ring_lattice` | **0** | `ring_k` | Ring with degree `k` (`k/2` each side) |
| `erdos_renyi` | **uses** `agent_initialization_rng` | `erdos_renyi_p` | Undirected G(N, p) |
| `small_world` | **uses** `agent_initialization_rng` | `small_world_k`, `small_world_p` | Watts–Strogatz: ring then rewire |

Neighbor lists are sorted for determinism.

**Do not** build topology with `environment_rng`. That would hitchhike on the execution-order stream ([05_RNG_AND_DETERMINISM.md](05_RNG_AND_DETERMINISM.md)).

---

## Placement MVP (both adapters)

```text
Placement is deterministic and RNG-free in MVP.
```

- Grid: row-major on sorted ids.
- Graph: sorted agents → consecutive node indices `(i, 0)`.

Even though `agent_initialization_rng:placement` is a **registered** child stream name in the ledger, MVP placement does not consume it.

---

## Move / speak / wait validation examples

### Always OK

```python
# Wait is always structurally accepted (alive agent, matching agent_id)
WaitAction(agent_id="agent_0")
```

### Grid move → `ENVIRONMENT_REJECTION`

Examples of rejected moves (validation time):

| Attempt | Why |
|---------|-----|
| Out of bounds | target outside `[0, side)` |
| Diagonal | not Manhattan-adjacent distance 1 |
| Self / stay as “move” to same cell | not 4-adjacent (distance 0) |
| Far jump | not adjacent |

At **execute** time, a move that is adjacent but occupied by another agent → `EXECUTION_CONFLICT` (not a validation rejection).

### Graph move → `ENVIRONMENT_REJECTION`

| Attempt | Why |
|---------|-----|
| `target_position[1] != 0` | must be `(node_id, 0)` |
| Node out of range | unknown node index |
| Non-adjacent nodes | not in topology adjacency |
| Occupied adjacent node (execute) | `EXECUTION_CONFLICT` |

### Speak adjacency

- Broadcast (`target_agent_id is None`): accepted at validate; audience = visible neighbors.
- Directed speak: target must exist and be **adjacent** (grid: 4-neighbor; graph: topology-adjacent), else `ENVIRONMENT_REJECTION`.
- Empty `content` never reaches the adapter — `SpeakAction` schema rejects `""` earlier ([04_CONFIG_AND_SCHEMAS.md](04_CONFIG_AND_SCHEMAS.md)).

```mermaid
flowchart TD
  P[ActionProposal] --> V{validate_action}
  V -->|accepted| E[execute_actions in order]
  V -->|rejected| FR[ActionResult failure INVALID_ACTION or ENVIRONMENT_REJECTION]
  E -->|cell/node free| OK[success + ExecutedAction]
  E -->|occupied| EC[EXECUTION_CONFLICT]
```

---

## Occupancy and `conflict_resolution_rng`

MVP conflict handling:

1. Engine shuffles execution order with **`environment_rng`**.
2. Adapter applies moves **sequentially** in that order.
3. First agent to claim a cell/node wins; later agents conflict.

`conflict_resolution_rng` is derived and recorded but **unused** in MVP.

---

## Tiny topology example

```python
import random
from core.config import TopologyParams
from environments.topology import TOPOLOGY_BY_NAME

ids = ["agent_0", "agent_1", "agent_2"]
params = TopologyParams()
topo = TOPOLOGY_BY_NAME["complete"](ids, random.Random(0), params)
print(topo.get_adjacency_list())
# each agent lists the other two (sorted)
```

For `"erdos_renyi"` / `"small_world"`, pass the **`agent_initialization_rng`** stream from the ledger, not a throwaway unseeded generator, if you care about reproducibility.

---

## How the engine uses the adapter (preview)

Per tick ([08_SIMULATION_ENGINE.md](08_SIMULATION_ENGINE.md)):

1. `collect_perceptions`
2. … cognition …
3. `validate_action` (logged)
4. `execute_actions` (authoritative re-validate + apply)
5. … memory / observe / metrics …
6. `step_world`

Replay restores `snapshot_state` / logged pre-states and re-executes without redrawing shuffle or calling `step_world` in execution replay mode.

---

## Student checklist

1. Where is `EnvironmentAdapter` defined?
2. What does the controller actually wire — grid mock or `GraphWorldAdapter`?
3. Which topologies consume `agent_initialization_rng`?
4. Difference between `ENVIRONMENT_REJECTION` and `EXECUTION_CONFLICT`?
5. Is MVP placement random?

Next: [08_SIMULATION_ENGINE.md](08_SIMULATION_ENGINE.md).
