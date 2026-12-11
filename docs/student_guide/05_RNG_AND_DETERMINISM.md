# 05 — RNG and Determinism

This chapter explains how the laboratory keeps randomness **controlled** and **reproducible**.

If two runs use the same scientific inputs, the **scientific outcomes** should match. That only works if every random draw comes from a named stream with a known seed.

**Related chapters:** [04_CONFIG_AND_SCHEMAS.md](04_CONFIG_AND_SCHEMAS.md) · [06_LOGGING_AND_ARTIFACTS.md](06_LOGGING_AND_ARTIFACTS.md) · [07_ENVIRONMENTS_AND_TOPOLOGY.md](07_ENVIRONMENTS_AND_TOPOLOGY.md) · [08_SIMULATION_ENGINE.md](08_SIMULATION_ENGINE.md) · [12_GATEWAY_AND_MOCK_LLM.md](12_GATEWAY_AND_MOCK_LLM.md)

---

## Why this exists

Without stream ownership, “seed=42” is meaningless: one module might call `random.random()` from the global generator and steal draws another module expected.

The laboratory therefore:

1. Starts from one integer **`run_seed`** (from `ExperimentConfig.run_seeds`).
2. Derives **named parent streams**.
3. Records those seeds in `run_manifest.json`.
4. Restricts who may consume which stream.

> **DO NOT MODIFY WITHOUT SUPERVISOR / CONTRACT CHANGE**  
> `src/core/ledger.py` derivation algorithm, parent stream names, and stream ownership rules are frozen scientific identity.

> **SAFE TO MODIFY AS A STUDENT**  
> Your module may use **injected** randomness only if a contract explicitly gives you a stream. Most student modules (memory, observer, evaluation) should be **RNG-free**. Planning that needs LLM randomness must go through the gateway / MockLLM path — do not invent a private `random.Random`.

---

## The ledger (`src/core/ledger.py`)

### `derive_stream_seed(run_seed, stream_name) -> int`

**Problem solved:** Turn `(run_seed, stream_name)` into a portable integer seed without using Python’s RNG during derivation.

**Callers:** controller (manifest + wiring), gateway/MockLLM setup, tests, any code that needs a documented stream seed.

**Parameters:**

| Name | Meaning |
|------|---------|
| `run_seed` | Integer parent seed for one run |
| `stream_name` | Registered parent or documented child name |

**Steps:**

1. Reject unknown names (`UnknownStreamError`).
2. Build UTF-8 payload `f"{run_seed}:{stream_name}"`.
3. Compute SHA-256 digest.
4. Take first 8 bytes as big-endian int, mask to **63 bits** (`& 0x7FFF_FFFF_FFFF_FFFF`) so `random.Random` accepts it portably.

**Returns:** positive 63-bit integer seed.

**Side effects:** none (pure function).

**RNG:** derivation itself does **not** call `random`.

**Failures:** `UnknownStreamError` if the name is not registered.

**Ignores on purpose:** memory type, policy type, topology, population size, placement. Those must not change stream seeds.

```python
from core.ledger import derive_stream_seed

s = derive_stream_seed(42, "environment_rng")
print(s)  # stable integer for (42, "environment_rng")
```

### `derive(run_seed, name) -> random.Random`

Builds `random.Random(derive_stream_seed(run_seed, name))`.

### `derive_all(run_seed) -> dict[str, int]`

Returns integer seeds for **all four parent** streams (the manifest key set).

### `registered_stream_names() -> frozenset[str]`

Closed set of names accepted by `derive` / `derive_stream_seed`.

### Registered names

**Parents** (also `PARENT_RNG_STREAM_NAMES` in schemas):

1. `environment_rng`
2. `conflict_resolution_rng`
3. `agent_initialization_rng`
4. `mock_llm_rng`

**Documented child** (registered for derivation, **not** a manifest parent key):

- `agent_initialization_rng:placement`

```mermaid
flowchart TD
  RS[run_seed] --> D[derive_stream_seed SHA-256]
  D --> E[environment_rng]
  D --> C[conflict_resolution_rng]
  D --> A[agent_initialization_rng]
  D --> M[mock_llm_rng]
  A -.->|child name only| P[agent_initialization_rng:placement]
```

---

## Ownership: who may draw from which stream

| Stream | Who uses it | What for | Notes |
|--------|-------------|----------|-------|
| `environment_rng` | Engine (execution-order shuffle); adapters may use for world stochasticity where applicable | Shuffle agent execution order each tick | **Not** for topology construction leftover hitchhiking |
| `conflict_resolution_rng` | — | Derived and **recorded** in manifests | **RESERVED UNUSED in MVP**. Occupancy conflicts use shuffle + sequential first arrival via `environment_rng` order |
| `agent_initialization_rng` | Topology constructors for Erdos–Renyi / Small World | Edge / rewiring draws | Placement in MVP is **RNG-free deterministic** |
| `mock_llm_rng` | MockLLM provider (via parent seed) | Deterministic mock completions | Policy must **not** own a separate LLM RNG |

Child `agent_initialization_rng:placement` exists as a registered name for future/documented placement streams, but **MVP placement does not consume RNG**.

---

## MockLLM child RNG (order-independent)

MockLLM does **not** keep one long-lived `Random` that advances forever across requests in a way that makes identity depend on call order of unrelated requests.

Instead, for each request it builds a **child** `random.Random` from:

```text
SHA-256(parent_seed + model_id + prompt + prompt_version)
```

where `parent_seed = derive_stream_seed(run_seed, "mock_llm_rng")`.

**Order independence:** the same `(parent_seed, model_id, prompt, prompt_version)` always yields the same child RNG starting state, regardless of which agent was planned first.

Policy modules must not invent their own LLM randomness outside this path.

More detail: [12_GATEWAY_AND_MOCK_LLM.md](12_GATEWAY_AND_MOCK_LLM.md).

---

## Consumption order breaks reproducibility

Even with a fixed seed, **the order of draws** matters for any stream that uses a long-lived `random.Random` object.

Tiny example:

```python
import random

def two_draws(seed: int, order: str) -> tuple[float, float]:
    rng = random.Random(seed)
    if order == "AB":
        a = rng.random()
        b = rng.random()
    else:  # "BA" — swapped consumption order
        b = rng.random()
        a = rng.random()
    return a, b

print(two_draws(7, "AB"))
print(two_draws(7, "BA"))
# Different pairs — same seed, different consumption order
```

In the laboratory:

- If the engine shuffled agents with `environment_rng`, then something else unexpectedly called `environment_rng.random()` first, the shuffle sequence would change.
- That is why stream **ownership** is strict: topology must not hitchhike on `environment_rng`; conflict stream stays unused rather than “borrowed” casually.

```mermaid
sequenceDiagram
  participant E as environment_rng
  participant Eng as Engine
  participant Bad as Unauthorized hitchhiker
  Note over Eng,E: Correct: only engine/adapters own draws
  Eng->>E: shuffle(order)
  Note over Bad,E: Incorrect: extra draw steals future shuffle state
  Bad->>E: random()
  Eng->>E: shuffle(order)
  Note over Eng: Reproducibility broken vs prior run
```

---

## Scientific determinism vs artifact determinism

| Kind | Must match across identical scientific runs? | Examples |
|------|-----------------------------------------------|----------|
| **Scientific determinism** | Yes | Action outcomes, perceptions (content), memory contents, behavior snapshot science fields, MockLLM text given same request identity, topology adjacency for same init seed, execution order given same `environment_rng` consumption |
| **Artifact / operational volatility** | No (may differ) | Wall-clock timestamps (`started_at_utc`, `ended_at_utc`), measured `duration_ms` / `latency_ms`, `git_sha` if checkout differs, host timing noise |
| **Cost log ordering** | Deterministic for observation units when the gateway records them in agent-tick order | `cost_logs.csv` row **order** is treated as deterministic; absolute latency values are still wall-clock |

When writing tests:

- Compare scientific fields and seeded structures.
- Do **not** assert that every timestamp or every `duration_ms` is bit-identical across machines.

Manifests still **record** volatile fields for provenance; recording ≠ requiring equality in scientific regression.

---

## How this connects to manifests

The controller calls something equivalent to `derive_all(run_seed)` and stores the four parent integers in `RunManifest.stream_seeds`.

- Ledger **computes**.
- Controller **records**.
- Engine **consumes** the `environment_rng` object it was given.
- Engine does **not** write the manifest.

See [06_LOGGING_AND_ARTIFACTS.md](06_LOGGING_AND_ARTIFACTS.md).

---

## Function quick reference

| Function | Pure? | Raises |
|----------|-------|--------|
| `derive_stream_seed` | yes | `UnknownStreamError` |
| `derive` | yes (returns new RNG) | `UnknownStreamError` |
| `derive_all` | yes | — (parents only) |
| `registered_stream_names` | yes | — |

---

## Student checklist

1. Can you explain why derivation ignores topology and population?
2. Which parent stream is derived-but-unused in MVP?
3. Why must policy not create its own LLM `Random`?
4. What is the difference between scientific determinism and timestamp equality?

Next: [06_LOGGING_AND_ARTIFACTS.md](06_LOGGING_AND_ARTIFACTS.md).
