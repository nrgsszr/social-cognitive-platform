# 12 — Gateway and Mock LLM

The **gateway** is the only legal door from cognition to language models.

Think of it as a locked lab cabinet: policies may knock (`complete`), but the engine, replay, and environment must never reach inside.

**Code home:** `src/core/gateway.py` (platform infrastructure, not a student research folder).

> **SAFE TO MODIFY AS A STUDENT**  
> Generally **not** this file. Student LLM *use* happens through `MockLLMPolicy` calling the injected gateway ([10_PLANNING_MODULES.md](10_PLANNING_MODULES.md)).

> **DO NOT MODIFY WITHOUT SUPERVISOR / CONTRACT CHANGE**  
> Pinned model registry, measurement “never cache”, CostGate as sole `cost_logs.csv` writer, MockLLM seed identity, retries/timeouts contracts.

---

## Why the gateway matters for scientific validity

If every module could call OpenAI/Anthropic/etc. directly:

- costs would be unaccounted
- model ids could silently drift (`gpt-…-latest`)
- exploration caches could leak into measurement
- call order could change RNG outcomes
- replay could accidentally invent new LLM calls

The gateway freezes **identity** (which model), **accounting** (cost CSV), **mode rules** (cache on/off), and **determinism** (mock provider seed math). That is part of the laboratory’s claim to comparable runs.

**Engine and replay must not call the gateway.** Live planning that needs an LLM goes: engine → `PolicyEngine.propose` → policy → gateway. Replay uses logged proposals instead ([14_REPLAY.md](14_REPLAY.md)).

---

## `LLMProvider` protocol

```text
async def complete(self, request: LLMRequest) -> LLMResponse
```

Anything that can answer a completion request can be injected. Phase 1 ships `MockLLMProvider`.

---

## `MockLLMProvider(parent_seed)`

`parent_seed` must be the ledger stream seed for `"mock_llm_rng"` (derived from `run_seed`). Controllers obtain it via `derive_stream_seed(run_seed, "mock_llm_rng")`.

### Deterministic, order-independent draws

For each request, the provider builds a **child RNG** from:

```text
SHA-256(parent_seed + model_id + prompt + prompt_version)
```

That identity matches the exact-match cache key fields (plus parent seed). Importantly:

- **`agent_id` / `tick` are not part of the child seed**
- Outcomes do not depend on “who called first” under concurrency
- Python `Random.getstate()` is never scientific identity

The mock then samples a choice among texts like `ACTION: wait`, `ACTION: move`, `ACTION: speak hello` (plus a tiny noise annotation). Cost for mock is **$0.0** and does not trip the spend ceiling.

`MockLLMPolicy` parses those `ACTION:` lines ([10_PLANNING_MODULES.md](10_PLANNING_MODULES.md)).

---

## `CostGate` — money and CSV discipline

| Responsibility | Detail |
|----------------|--------|
| Budget | Enforces `max_auto_spend_usd` on projected spend |
| Sole writer | Only CostGate writes `cost_logs.csv` |
| Deterministic rewrite | Rows rewritten sorted by `(tick, agent_id, buffer_seq)` so concurrent completion order does not scramble the file |
| Dry-run | `estimate_dry_run(...)` returns a float USD estimate and **does not** write CSV |

`buffer_seq` is an insertion index among pending observations so ties stay stable.

---

## `LLMGateway` — the door policy authors call

### Pinned models

```text
PINNED_MODEL_IDS = ("mock-llm-v1",)
```

Unknown, deprecated, or aliased ids raise **`ModelNotAllowedError`** (fail loud; never silently rewrite to a pinned id).

### Construction / `from_configs`

`LLMGateway.from_configs(experiment, simulation, ...)` **requires** an explicit `run_seed` or `mock_llm_parent_seed`. Silent fallback to `experiment.run_seeds[0]` is rejected so multi-seed experiments cannot accidentally bind every seed to the first MockLLM stream.

### Exploration vs measurement cache

| `execution_mode` | Exact-match cache |
|------------------|-------------------|
| `exploration` | **On** — cache + thread-safe **single-flight** (one leader call per key; waiters share the result) |
| `measurement` | **Off** — never caches; `cache_hit` forced false for science |

Semantic cache is **not** implemented in any Phase-1 mode.

Controller double-checks: if mode is measurement and `gateway.cache_enabled` is somehow true, it raises ([15_CONTROLLER_AND_CLI.md](15_CONTROLLER_AND_CLI.md)).

### Retries and timeout

- `DEFAULT_MAX_RETRIES = 2` (so attempts = retries + 1)
- Provider call wrapped in `asyncio.wait_for` with simulation `timeout_seconds`
- Timeout → **`LLMTimeoutError`**
- Exhausted non-timeout failures → **`ProviderError`**
- Over budget → **`CostBudgetExceededError`**

---

## Error cheat sheet

| Error | Meaning |
|-------|---------|
| `ModelNotAllowedError` | Bad / aliased / mismatched `model_id` |
| `LLMTimeoutError` | Provider exceeded timeout |
| `ProviderError` | Provider failed after retries |
| `CostBudgetExceededError` | Spend would exceed `max_auto_spend_usd` |

Planning may surface some of these to the engine, which can trigger fallback waits. That is operational safety, not a license to hide failures from logs.

---

## Who may call whom (dependency honesty)

```text
Controller  → constructs LLMGateway (composition root)
MockLLMPolicy → gateway.complete
Engine      → PolicyEngine only (not gateway)
Replay      → forbidden policy; no gateway
Memory / Observer / Evaluation → no gateway
CostGate    → sole cost_logs.csv writer (via gateway path)
```

---

## Beginner mental model

1. **Pin** the model name so papers cite a real id.
2. **Route** every completion through one door.
3. **Account** every observation unit in CSV.
4. **Disable cache** when measuring treatment effects.
5. **Derive** mock randomness from the ledger stream, not from wall-clock or call order.

Violate any of those and two “same seed” runs can stop being comparable.

---

## Where to go next

- Policy that uses the gateway: [10_PLANNING_MODULES.md](10_PLANNING_MODULES.md)
- RNG streams / `mock_llm_rng`: [05_RNG_AND_DETERMINISM.md](05_RNG_AND_DETERMINISM.md)
- Why replay refuses this path: [14_REPLAY.md](14_REPLAY.md)
- Controller wiring: [15_CONTROLLER_AND_CLI.md](15_CONTROLLER_AND_CLI.md)
