# 10 — Planning Modules

Planning answers:

> “Given perception + memory, what **one** action should this agent propose?”

The engine calls `PolicyEngine.propose` and then asks the **environment** whether that action is legal. Your policy must **not** move agents itself.

**Where this sits.** After memory retrieval, before validation/execution. See [08_SIMULATION_ENGINE.md](08_SIMULATION_ENGINE.md).

**Code home:** `src/modules/planning/mock_policy.py`, protocol in `src/core/protocols.py`.

---

## Protocol: `PolicyEngine`

```text
propose(agent_id, perception, memory, tick) -> ActionProposal
```

`ActionProposal` is a closed union of actions (see schemas). Phase 1 taxonomy is only:

| Type | Meaning (informal) |
|------|--------------------|
| `wait` | Do nothing this tick |
| `speak` | Say something (may target another agent) |
| `move` | Attempt to go to a target position |

There is **no** open-ended “do anything” string. If you invent a fourth action type, the laboratory will reject it at the schema / taxonomy boundary.

> **SAFE TO MODIFY AS A STUDENT**  
> New policy classes under `src/modules/planning/` that implement `propose` and respect import rules.

> **DO NOT MODIFY WITHOUT SUPERVISOR / CONTRACT CHANGE**  
> Closed action taxonomy, `PolicyEngine.propose` signature, engine fallback rules, gateway ownership of LLM RNG.

---

## Two reference policies

| Class | Uses gateway? | Role |
|-------|---------------|------|
| `MockLLMPolicy` | Yes (injected) | LLM-mediated planner via mock text |
| `Level0BaselinePolicy` | **Never** | Fixed 3-candidate baseline, local score/select |

Controller maps `policy_type`: `mock_llm` → `MockLLMPolicy`, `level0_baseline` → `Level0BaselinePolicy` ([15_CONTROLLER_AND_CLI.md](15_CONTROLLER_AND_CLI.md)).

---

## `LLMGatewayPort` (local to the planning file)

`MockLLMPolicy` does **not** import the full `LLMGateway` class for its type hint. Inside `mock_policy.py` there is a narrow protocol:

```text
async def complete(self, request: LLMRequest) -> LLMResponse
```

named `LLMGatewayPort`. That keeps planning dependent on a **door**, not on CostGate internals. The real object injected at runtime is still the platform gateway ([12_GATEWAY_AND_MOCK_LLM.md](12_GATEWAY_AND_MOCK_LLM.md)).

---

## `MockLLMPolicy` — how a tick’s proposal is built

Constructor fields:

| Field | Meaning |
|-------|---------|
| `gateway` | Injected `LLMGatewayPort` |
| `run_id` | Non-empty run id stamped on `LLMRequest` |
| `model_id` | Default `"mock-llm-v1"` |
| `prompt_version` | Default `"v1"` |

**Does not own LLM RNG.** Randomness for mock completions lives inside `MockLLMProvider` / the ledger `mock_llm_rng` stream. The policy only builds a prompt, calls `complete`, and parses text.

### Step-by-step `propose`

1. **Build prompt** from agent id, tick, position, visible ids, and `len(memory.retrieved_records)`. It ends with a closed choice instruction: `ACTION: wait | move | speak`.
2. Wrap that in an **`LLMRequest`** (`model_id`, `prompt`, `prompt_version`, `run_id`, `tick`, `agent_id`).
3. Call the gateway’s async `complete(...)`. Because `propose` itself is **synchronous** (engine workers), `MockLLMPolicy` uses a **private** local helper to wait for that async call. That helper is an implementation detail of the reference class — **not** a student-facing platform API. Names starting with `_` are normally private; study the pattern in `mock_policy.py` rather than importing private helpers into your own module (see [17_HOW_TO_ADD_A_NEW_MODULE.md](17_HOW_TO_ADD_A_NEW_MODULE.md)).
4. **Parse** the response text (case-insensitive):
   - contains `action: speak` → `SpeakAction(content="hello", target_agent_id=None)`
   - contains `action: move` → `MoveAction` to `(x+1, y)` from current perception position
   - otherwise → `WaitAction`

So the mock LLM chooses a **label**; the policy maps labels onto concrete schema objects with Phase-1 frozen details (`"hello"`, eastward step).

### What MockLLMPolicy must not do

- Draw from `environment_rng` or invent its own `random.Random` for science identity
- Call the environment adapter
- Bypass the gateway and talk to a provider directly

---

## `Level0BaselinePolicy` — LLM-free baseline

No gateway constructor argument. No network. No prompt.

Frozen constant: **`LEVEL0_CANDIDATE_SET_SIZE = 3`**.

### Always build exactly three candidates

1. `WaitAction`
2. `SpeakAction(content="hello", target_agent_id=None)`
3. `MoveAction` with a **deterministic** target from perception (below)

### Move target rules (from perception only)

| Situation | Target position |
|-----------|-----------------|
| `visible_agent_ids` empty | `(x+1, y)` |
| First visible id is all digits | `(int(first_id), 0)` — graph-style node hint |
| Otherwise | `(x+1, y)` — deterministic “east” stand-in |

These rules use **only** `Perception`. The policy never asks the adapter for map bounds.

### Local validate ≠ adapter validation

`_validate_and_score` checks only whether `action_type` is in the closed set `{move, speak, wait}`. That is a **taxonomy** check.

It does **not** call `environment.validate`. Illegal-in-the-world moves can still be proposed; the adapter may reject them later. That separation is intentional so Level-0 stays environment-blind.

### Local taxonomy scores

| Candidate | Score if taxonomically valid |
|-----------|------------------------------|
| wait | `3.0` |
| speak | `2.0` |
| move | `1.0` |
| invalid | `-1.0` |

**Select:** among taxonomically valid candidates, take the **maximum score**. With the fixed set above, that means Level-0 prefers **wait**, then speak, then move. Ties would fall back to generation order, but scores already encode wait > speak > move.

---

## How to add another policy without violating contracts

1. Implement `propose(agent_id, perception, memory, tick) -> ActionProposal`.
2. Return only closed taxonomy actions (`WaitAction` / `SpeakAction` / `MoveAction` with required fields).
3. If you need an LLM: accept an injected gateway port; never construct providers inside the policy; never own mock RNG.
4. If you are a baseline: do **not** import gateway.
5. Do not import environments, engine internals, observer, or evaluation.
6. Wire via controller `_build_policy` + allowed `policy_type` **only with supervisor / contract change** for new enum values.
7. Do not implement `propose_batch` in Phase 1 (documented future extension only).

A good new policy changes **decision logic**, not phase order, schemas, or artifact writers.

---

## Planning vs fallback (engine territory)

If `propose` raises or times out at the engine boundary, the **engine** may commit a fallback `WaitAction` with `action_origin="fallback"`. That is not your policy “helping.” Observers later exclude fallbacks from drift ([11_BEHAVIOR_AND_OBSERVATION.md](11_BEHAVIOR_AND_OBSERVATION.md)).

> **DO NOT MODIFY WITHOUT SUPERVISOR / CONTRACT CHANGE**  
> Engine fallback synthesizer and timeout semantics.

---

## Mini comparison

| Question | `MockLLMPolicy` | `Level0BaselinePolicy` |
|----------|-----------------|------------------------|
| Needs gateway? | Yes | No |
| Uses memory contents? | Prompt includes `memory_n` count | Receives memory but ignores it (`del memory`) |
| Determinism source | Mock provider + cache identity | Fixed candidates + scores |
| Typical use | LLM-mediated arm | Non-LLM control arm |

---

## Where to go next

- Memory input shape: [09_MEMORY_MODULES.md](09_MEMORY_MODULES.md)
- Gateway, cache, cost: [12_GATEWAY_AND_MOCK_LLM.md](12_GATEWAY_AND_MOCK_LLM.md)
- What happens after propose: [08_SIMULATION_ENGINE.md](08_SIMULATION_ENGINE.md)
- Wiring `policy_type`: [15_CONTROLLER_AND_CLI.md](15_CONTROLLER_AND_CLI.md)
