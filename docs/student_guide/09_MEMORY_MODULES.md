# 09 — Memory Modules

Memory answers one question for the planner:

> “Given what I see **right now**, what past experiences should I remember?”

The engine never opens your memory files or guesses your storage format. It only calls two methods on a `MemoryEngine`. That is **cognition-blind** design: the laboratory kernel stays fixed while you swap memory designs for science.

**Where this sits in the tick.** After perception, before planning. See [08_SIMULATION_ENGINE.md](08_SIMULATION_ENGINE.md) and the causal chain in [02_BIG_PICTURE_ARCHITECTURE.md](02_BIG_PICTURE_ARCHITECTURE.md).

**Code home:** `src/modules/memory/` (reference implementations) and the protocol in `src/core/protocols.py`.

---

## Protocol: `MemoryEngine`

```text
retrieve(agent_id, perception, tick) -> MemoryContext
store(record: ExperienceRecord) -> None
```

| Method | When the engine calls it | What you return / do |
|--------|--------------------------|----------------------|
| `retrieve` | Early in the tick, per agent | A `MemoryContext` the policy may read |
| `store` | After the action outcome exists | Persist an `ExperienceRecord` (or deliberately ignore it) |

Important types (definitions live in `core.schemas` — see [04_CONFIG_AND_SCHEMAS.md](04_CONFIG_AND_SCHEMAS.md)):

- **`Perception`** — what the agent can see this tick (position, visible ids, …). Not the full world.
- **`ExperienceRecord`** — the full “what I proposed / what happened” package after execution.
- **`MemoryContext`** — `agent_id`, `tick`, `retrieved_records` (list of past experiences), optional `summary` string.

> **SAFE TO MODIFY AS A STUDENT**  
> New `MemoryEngine` classes under `src/modules/memory/`, as long as they honor the protocol and import rules below.

> **DO NOT MODIFY WITHOUT SUPERVISOR / CONTRACT CHANGE**  
> `MemoryEngine` method signatures, `MemoryContext` / `ExperienceRecord` fields, engine call order (retrieve before propose, store after outcome).

---

## Hard rules (beginner checklist)

1. **No environment imports.** Memory must not call the adapter or read occupancy maps. You only see `Perception` and stored records.
2. **No gateway imports.** Memory does not call the LLM. Embeddings in the mock vector engine are **local hash math**, not an API call.
3. Keep complexity beginner-level for Phase 1 reference engines. Fancy neural retrieval is a future research module, not a license to break contracts.

If you need a model call or world truth, you are in the wrong module. Planning uses the gateway ([10_PLANNING_MODULES.md](10_PLANNING_MODULES.md)); the world lives in environments ([07_ENVIRONMENTS_AND_TOPOLOGY.md](07_ENVIRONMENTS_AND_TOPOLOGY.md)).

---

## Three reference engines

All three are exported from `modules.memory` and wired by the controller from `ExperimentConfig.memory_type` (`null` / `fifo` / `vector`). See [15_CONTROLLER_AND_CLI.md](15_CONTROLLER_AND_CLI.md).

### 1. `NullMemoryEngine` — “remember nothing”

| Operation | Behavior |
|-----------|----------|
| `retrieve` | Always empty: `retrieved_records=[]`, `summary=None` |
| `store` | No-op (ignores the record) |

**When to choose it**

- Ablation / control: measure planning **without** memory.
- Debugging a policy that should not depend on history.
- Replay isolation sometimes uses null memory so disk history is not reopened ([14_REPLAY.md](14_REPLAY.md)).

Think of it as a blank notebook that refuses to take notes.

---

### 2. `FifoMemoryEngine` — “keep the last N notes”

Constructor: `FifoMemoryEngine(capacity=32)` by default (`capacity` must be `>= 1`).

| Idea | Detail |
|------|--------|
| Storage | One `collections.deque` **per agent**, with `maxlen=capacity` |
| `store` | `append` the new `ExperienceRecord` |
| Overflow | Oldest entry drops automatically (FIFO = first in, first out) |
| `retrieve` | Returns **all** currently buffered records for that agent (perception is unused) |
| `summary` | Always `None` |

**When to choose it**

- Simple episodic memory for smoke runs and baselines.
- Experiments where “how much recent history” (`fifo_memory_capacity`) is the treatment.
- Teaching: easiest engine to reason about.

Tiny mental model:

```text
capacity = 3

store A → [A]
store B → [A, B]
store C → [A, B, C]
store D → [B, C, D]   # A dropped
```

---

### 3. `MockVectorMemoryEngine` — “fake embeddings, real ranking”

This is a **complete deterministic stand-in**, not an empty stub. It never talks to a real embedding API.

| Parameter | Default | Role |
|-----------|---------|------|
| `embedding_dimensions` | `8` | Length of each embedding vector |
| `top_k` | `5` | How many nearest memories to return |
| `capacity` | `None` | Optional max entries per agent; oldest dropped when set |
| `embedding_model_id` | `"mock-emb-v1"` | Pinned id mixed into the hash (scientific identity) |

**How embeddings are made (high level)**

1. Build a **fingerprint string** from perception or from a stored record.
2. Hash with **SHA-256** of `embedding_model_id + fingerprint`.
3. Turn digest bytes into floats in roughly `[-1, 1]`, stretch to `embedding_dimensions`.
4. **L2-normalize** the vector (divide by its length) so cosine ranking is stable.

**Fingerprints (what gets hashed)**

- Perception: agent id, tick, position, visible agent ids.
- Record: agent id, tick, proposed action type, success, action origin.

**Retrieve**

1. Embed the current perception fingerprint (query).
2. Rank this agent’s stored entries by **cosine similarity** to the query.
3. Keep the top `top_k`.
4. Set `summary` to a short string like  
   `mock-vector top_k=… model=mock-emb-v1 dims=8`.

**Store**

Embed the record fingerprint, append; if `capacity` is set and the list is too long, drop from the front.

**When to choose it**

- You want retrieval that depends on **similarity to current perception**, not “everything recent.”
- You need a pinned, seed-free, order-stable ranking for tests.
- You are preparing for real vector memory later without changing the protocol.

Controller note: for `memory_type="vector"`, the composition root currently passes `capacity=experiment.fifo_memory_capacity` into this engine (same config knob reused). See `_build_memory` in [15_CONTROLLER_AND_CLI.md](15_CONTROLLER_AND_CLI.md).

---

## Tiny cosine example (why L2-normalize helps)

Cosine similarity for two vectors \(a\) and \(b\) is:

\[
\cos(a,b) = \frac{a \cdot b}{\|a\|\,\|b\|}
\]

After L2-normalization, \(\|a\|=\|b\|=1\), so cosine collapses to a plain **dot product**:

```python
def cosine(a, b):
    return sum(x * y for x, y in zip(a, b))
```

That is exactly what `_cosine` does inside `MockVectorMemoryEngine` once vectors are normalized.

Example with 2-D unit vectors:

```text
query = (1.0, 0.0)
mem_A = (1.0, 0.0)   → cosine = 1.0   (identical direction)
mem_B = (0.0, 1.0)   → cosine = 0.0   (orthogonal)
mem_C = (-1.0, 0.0)  → cosine = -1.0  (opposite)
```

Ranking for `top_k=1` would return `mem_A`. Higher dimension (default 8) works the same way; only the numbers get longer.

---

## Choosing an engine for an experiment

| Goal | Prefer |
|------|--------|
| No memory confound | `NullMemoryEngine` |
| Recent history only | `FifoMemoryEngine` |
| Perception-conditioned recall | `MockVectorMemoryEngine` |
| Fair Δs across seeds | Same `memory_type` + capacity/dims pins in both arms; change **one** treatment at a time |

Memory does **not** choose actions. It only supplies `MemoryContext` to the policy ([10_PLANNING_MODULES.md](10_PLANNING_MODULES.md)). Evaluation later reads **behavior** logs, not your internal deques ([13_EVALUATION.md](13_EVALUATION.md)).

---

## How to add another memory engine without breaking the lab

1. Implement `retrieve` / `store` with the exact signatures.
2. Import only schemas (and stdlib). No `environments`, no `core.gateway`.
3. Register it in the controller factory (`_build_memory`) **and** extend allowed `memory_type` values in config **only with supervisor approval** — config enums are frozen contracts.
4. Add tests that prove determinism for a fixed sequence of `store`/`retrieve` calls.

Until config + controller wiring exist, you can still unit-test your class in isolation.

---

## Common mistakes

| Mistake | Why it hurts |
|---------|----------------|
| Importing the adapter “just to peek at neighbors” | Violates cognition/env separation; breaks fair comparisons |
| Calling the LLM to embed text | Gateway ownership and cost/determinism move into memory illegally |
| Returning different shapes than `MemoryContext` | Engine/policy contracts break |
| Mutating shared global state across agents | Per-agent isolation is part of scientific clarity |

---

## Where to go next

- Planning consumes your `MemoryContext`: [10_PLANNING_MODULES.md](10_PLANNING_MODULES.md)
- Experience records are produced after execute: [08_SIMULATION_ENGINE.md](08_SIMULATION_ENGINE.md)
- Wiring `memory_type` from YAML: [15_CONTROLLER_AND_CLI.md](15_CONTROLLER_AND_CLI.md)
- Adding a module end-to-end: [17_HOW_TO_ADD_A_NEW_MODULE.md](17_HOW_TO_ADD_A_NEW_MODULE.md)
