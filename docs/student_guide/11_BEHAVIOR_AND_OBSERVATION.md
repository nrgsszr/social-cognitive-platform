# 11 — Behavior and Observation

Observation answers:

> “What just happened for this agent, and how do we **score** it for science?”

The observer is a **thermometer**, not a thermostat. It measures; it must not change the room.

**Where this sits.** After action execution (and memory store), still inside the tick. The engine writes snapshots to `behavior.jsonl`. Evaluation reads them later ([13_EVALUATION.md](13_EVALUATION.md)).

**Code home:** `src/modules/behavior/observer.py` plus golden-dataset helpers under the same package.

---

## Protocol: `BehaviorObserver`

```text
observe(run_id, perception, proposed_action, action_result) -> BehavioralSnapshot
```

`DefaultBehaviorObserver` is the Phase-1 reference implementation.

> **SAFE TO MODIFY AS A STUDENT**  
> Observer scoring logic and golden-dataset generators under `src/modules/behavior/`, if you keep the protocol and non-intervention rules.

> **DO NOT MODIFY WITHOUT SUPERVISOR / CONTRACT CHANGE**  
> Who writes `behavior.jsonl` (engine/logger path), snapshot schema fields, and the rule that fallback ticks are excluded from drift via `included_in_drift_calculation`.

---

## Observing vs evaluating vs changing behavior

Keep these three jobs separate:

| Job | Who | Allowed to change agents / world / LLM? |
|-----|-----|------------------------------------------|
| **Observe** | `BehaviorObserver` | **No** — read-only instrument |
| **Evaluate** | `macro_eval` after the run | **No** — reads logs, writes `evaluation.json` |
| **Change behavior** | Policy / memory / environment | Yes, within their contracts |

### Observer must not

- Open files or write logs itself (no I/O)
- Call the gateway / LLM
- Mutate agent state, memory, or environment
- “Fix” a bad action by replacing it
- Decide to skip a tick

If your observer starts intervening, your metrics become confounded with your interventions.

---

## What `DefaultBehaviorObserver.observe` computes

Inputs: `run_id`, current `perception`, the `proposed_action`, and the `action_result` after execution.

### Inclusion flag

```text
included_in_drift_calculation = (action_result.action_origin != "fallback")
```

Fallback waits still get a snapshot (we record that fallback happened), but they are **out** of drift / cooperation means that use the inclusion filter.

### Metrics dict

| Key | Value |
|-----|-------|
| `is_cooperative` | `1.0` iff **included** AND `success` AND executed action type is `"speak"`; else `0.0` |
| `used_fallback` | `1.0` if origin is `"fallback"`, else `0.0` |

Important nuance from contracts: a successful environmental wait that came from **planning fallback** still has `action_origin="fallback"`, so `is_cooperative` stays `0.0` and the tick is excluded from drift. Cooperation is not “any success”; it is **successful speak on included ticks**.

Other snapshot fields copy identity and outcomes (`proposed_action_type`, `success`, `executed_action_type`, `failure_reason`, …) for later analysis.

---

## Scientific constants (tolerance bands)

These are **not** bit-for-bit equality gates. They are explicit Phase-1 bands:

| Constant | Value | Role |
|----------|-------|------|
| `DRIFT_MAGNITUDE_THRESHOLD` | `0.25` | Cooperation gap large enough to call “drift” |
| `FALLBACK_CONFOUND_RATE_THRESHOLD` | `0.5` | Fallback burst that confounds drift claims |
| `COOPERATION_RATE_TOLERANCE` | `0.05` | Tolerance used in scientific regression tests |

---

## Pure trajectory helpers

These functions take a sequence of `BehavioralSnapshot`s. They do **not** touch disk.

### `trajectory_cooperation_rate(snapshots)`

Mean of `metrics["is_cooperative"]` over snapshots with `included_in_drift_calculation=True`. If none included → `0.0`.

### `trajectory_drift_magnitude(snapshots, n_ticks=...)`

1. Keep included snapshots only.
2. Split ticks at `n_ticks // 2` (first half vs second half).
3. Return absolute difference of half-wise mean cooperation.
4. Return `0.0` if fewer than two distinct included ticks, or if either half has **no** included snapshots (empty half = missing evidence, **not** “zero cooperation”).

### `classify_trajectory_phase(...)`

Labels a trajectory for golden-dataset / regression work:

| Label | Informal meaning |
|-------|------------------|
| `known_synthetic_drift` | Real included-vs-included gap ≥ threshold, not explained away as fallback confound |
| `confounded_drift` | Apparent gap / missing halves tied to fallback or exclusion bursts |
| `no_drift` | Stable enough under the thresholds |

You will see these labels on synthetic golden trajectories, not as something the live observer writes into every run.

---

## Golden dataset generator

The generator under `modules.behavior` may write **only** under:

```text
data/golden_datasets/
```

It is for **calibration tests** (known synthetic drift vs confounded vs none). It is **not** the writer of live run artifacts (`behavior.jsonl`, `evaluation.json`, …).

> **DO NOT MODIFY WITHOUT SUPERVISOR / CONTRACT CHANGE**  
> Letting the generator write into `runs/` or overwrite evaluation ownership.

---

## Tiny inclusion example

Suppose four snapshots for one agent:

| Tick | origin | success | executed | included? | is_cooperative |
|------|--------|---------|----------|-----------|----------------|
| 0 | policy | True | speak | yes | 1.0 |
| 1 | fallback | True | wait | **no** | 0.0 |
| 2 | policy | True | wait | yes | 0.0 |
| 3 | policy | False | speak | yes | 0.0 |

Cooperation rate over included ticks = mean of `{1.0, 0.0, 0.0}` = **1/3**.  
The fallback tick is ignored for that mean even though the wait “succeeded” in the world.

---

## Common mistakes

| Mistake | Fix |
|---------|-----|
| Counting agents as independent replicates | Experimental unit is the **run/seed** ([13_EVALUATION.md](13_EVALUATION.md)) |
| Treating fallback success as cooperation | Require included + success + speak |
| Writing JSON from `observe` | Engine owns `behavior.jsonl` |
| Calling gateway to “judge” text | Observer stays LLM-free |

---

## Where to go next

- How those snapshots become `evaluation.json`: [13_EVALUATION.md](13_EVALUATION.md)
- Fallback origins from planning timeouts: [08_SIMULATION_ENGINE.md](08_SIMULATION_ENGINE.md) and [10_PLANNING_MODULES.md](10_PLANNING_MODULES.md)
- Replay re-observes with identical inputs: [14_REPLAY.md](14_REPLAY.md)
