# 14 — Replay

Replay answers:

> “Can we **re-read** or **re-apply** a finished run without inventing new plans?”

It is an analysis / reproduction tool for **recorded** artifacts. It is not a second opinion from a live LLM.

**Code home:** `src/modules/replay/replay_engine.py` (platform Phase 7).

> **SAFE TO MODIFY AS A STUDENT**  
> Usually you **consume** replay APIs in tests or analysis. Changing replay semantics is not ordinary homework.

> **DO NOT MODIFY WITHOUT SUPERVISOR / CONTRACT CHANGE**  
> No-planning invariant, no-gateway invariant, original artifact byte-stability, `is_replay=True` outputs only under `replay/`, and the three-mode honesty table below.

---

## Three modes — be honest (from freeze docs)

Architecture and contracts distinguish **three different operations**. Only some are “ReplayEngine.”

| Mode | Supported? | What actually happens |
|------|------------|------------------------|
| **Event / state reconstruction** | Yes | Read original JSONL; rebuild timeline; optional annotated copies under `replay/` |
| **Deterministic execution replay** | Yes, limited | Restore logged pre-tick state; apply **logged** proposals in **logged** order; validate→execute→store→observe→emit |
| **Stochastic experiment reproduction** | Yes, **as a new run** | Not ReplayEngine — a fresh `engine.run()` with the same `run_seed` + MockLLM + frozen configs |

If someone says “replay the LLM bit-for-bit,” that claim is **false** for live providers and **out of scope** for `ReplayEngine`. Stochastic reproduction is a **new seeded run**, not replay.

---

## `ReplayEngine(run_dir)`

Construct with the path to an existing run directory (the folder that already contains `events.jsonl`, etc.).

| Property | Path |
|----------|------|
| `run_dir` | Original run |
| `replay_dir` | `run_dir / "replay"` — **only** place replay writes |

---

## `reconstruct() -> ReconstructedTimeline`

**No world mutation.** Reads `events.jsonl` and `behavior.jsonl`, then fills in-memory maps:

- perceptions by tick / agent
- proposals by tick / agent
- results by tick / agent
- execution order by tick
- state snapshots by tick
- plus the raw event list and behavior snapshots

Use this when you want to **inspect** what was logged without re-executing physics.

---

## `write_reconstruction_artifacts`

Writes annotated reconstruction copies **under `replay/` only**, with logger constructed as `SimulationLogger(..., is_replay=True)`.

- Re-emits engine records via the logger (`preserve_causal_identity=True`)
- Writes behavior snapshots through the logger helper
- Writes `replay_manifest.json` with `is_replay=True`

Original root files must remain untouched.

---

## `run_execution_replay(...)`

This is the limited **execution** mode.

### Allowed pipeline (per tick)

```text
restore logged pre-states
  → validate logged proposals (logged order)
  → execute
  → store (isolated memory)
  → observe
  → emit metrics
```

### Explicitly forbidden

| Forbidden | Why |
|-----------|-----|
| Policy / `propose` | Would invent new actions |
| Gateway / LLM | Would invent new text / cost rows |
| `environment_rng` shuffle redraw | Would desynchronize order vs logged order |
| `step_world` | Phase 9 endogenous physics is not re-run in this mode; next tick uses logged snapshot instead |

### `_ForbiddenPolicy`

Replay installs a stub policy whose `propose` always raises **`ReplayMustNotPlanError`**. If any code path accidentally reaches planning, the failure is loud.

### Inputs used instead of planning

From the reconstructed timeline (and related logs):

- logged `ActionProposal`s
- logged execution order
- logged origins / planning failure reasons
- logged pre-tick `AgentState` snapshots
- logged perceptions (synthesized only if missing, from state)

### Memory / observer

Defaults: isolated `NullMemoryEngine` and `DefaultBehaviorObserver` unless you inject others. Original on-disk memory is never reopened as a shared mutable store.

### Originals stay byte-stable

Before/after fingerprints of original artifacts (`events.jsonl`, `behavior.jsonl`, `evaluation.json`, manifests, `cost_logs.csv`, …) must match. Replay mutates **only** `replay/`.

Optional: `write_evaluation_artifact=True` writes evaluation under **`replay/`**, not into the original root.

### What is expected to match vs allowed to differ

**Expected to match** (snapshot-complete MVP adapters): environmental `ActionResult` fields and observer snapshots given identical inputs.

**Allowed to differ:** wall-clock `duration_ms`, UTC stamps, new-file sequence numbers (except copied causal ids), absence of new cost CSV rows on the original.

**Not guaranteed:** live LLM bit-for-bit identity; adapters with hidden state missing from `snapshot_state()`.

---

## What replay is NOT (say this out loud)

1. **Not** “press play and the live model says the same tokens.”
2. **Not** a silent second experiment that still calls MockLLM.
3. **Not** permission to overwrite the scientific record in the original run folder.
4. **Not** a substitute for matched-seed Δs across conditions ([13_EVALUATION.md](13_EVALUATION.md)).

When you need stochastic reproduction under MockLLM, run the controller/engine again with the same seed in **measurement** mode ([12_GATEWAY_AND_MOCK_LLM.md](12_GATEWAY_AND_MOCK_LLM.md), [15_CONTROLLER_AND_CLI.md](15_CONTROLLER_AND_CLI.md)). That is mode 3 in the table — honest labeling matters for papers and code review.

---

## Beginner workflow

```text
1. Finish a normal run → runs/<stamp>_<experiment_id>/
2. ReplayEngine(that_dir).reconstruct()          # inspect
3. write_reconstruction_artifacts()               # optional copies under replay/
4. run_execution_replay(environment=..., ...)    # re-apply logged actions
5. Compare replay/ outputs; never “fix” originals by hand
```

---

## Where to go next

- Engine live phases vs replay phases: [08_SIMULATION_ENGINE.md](08_SIMULATION_ENGINE.md)
- Gateway exclusion: [12_GATEWAY_AND_MOCK_LLM.md](12_GATEWAY_AND_MOCK_LLM.md)
- Evaluation under `replay/`: [13_EVALUATION.md](13_EVALUATION.md)
- Freeze source: `docs/ARCHITECTURE.md` §9 and `docs/CONTRACTS.md` §22.7
