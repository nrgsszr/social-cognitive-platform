# 13 — Evaluation

Evaluation answers:

> “After the run finished, what are the **run-level** scientific summary numbers?”

It is **not** part of the 9-phase tick loop. It runs afterward (controller calls it; tests may call it). It must not invent new actions or call models.

**Code home:** `src/modules/evaluation/macro_eval.py`.

> **SAFE TO MODIFY AS A STUDENT**  
> Metric formulas and helpers in `macro_eval.py` **within** frozen report field names and inclusion rules — coordinate with your supervisor when changing scientific definitions.

> **DO NOT MODIFY WITHOUT SUPERVISOR / CONTRACT CHANGE**  
> Sole-writer rule for `evaluation.json`, experimental unit = run/seed, matched-contrast key names, and “evaluation must not call engine propose / gateway.”

---

## Sole writer: `evaluation.json`

Only `macro_eval.py` may write `evaluation.json` into a run directory (or into `replay/` when asked during replay). The engine does not. The controller does not compute the math itself — it **invokes** `write_evaluation`.

---

## Public API (what you actually call)

| Function | Role |
|----------|------|
| `load_behavior_snapshots(run_dir)` | Read `behavior.jsonl` → list of `BehavioralSnapshot` |
| `cooperation_rate(snapshots)` | Run-level (or subset) cooperation mean |
| `drift_magnitude(snapshots, n_ticks=...)` | First/second-half cooperation gap |
| `build_evaluation_report(...)` | Build `EvaluationReport` in memory |
| `write_evaluation(run_dir, ...)` | Build + write `evaluation.json` |
| `compute_matched_seed_contrasts(control, treatment)` | Paired Δs across seeds (pure; not stored in a single-run file) |

---

## Experimental unit = run / seed

- One simulation run (one `run_seed`, one run directory) is **one** experimental unit.
- `cooperation_rate` and `drift_magnitude` on `EvaluationReport` are **run-level scalars**.
- `per_agent` is nested detail for debugging / stratification.
- **Never** treat each agent as an independent replicate when computing Δs between conditions.

If you average 25 agents inside one seed and call that “N=25,” you are inflating sample size incorrectly for this laboratory’s Phase-1 contract.

---

## Inclusion rules (empty-half honesty)

Both `cooperation_rate` and `drift_magnitude` use only snapshots with:

```text
included_in_drift_calculation == True
```

Fallback ticks are excluded (the observer already set the flag; see [11_BEHAVIOR_AND_OBSERVATION.md](11_BEHAVIOR_AND_OBSERVATION.md)).

### Cooperation rate

Mean of `metrics["is_cooperative"]` over included snapshots. If none included → `0.0`.

### Drift magnitude

1. Included snapshots only.
2. Split at `n_ticks // 2`.
3. Absolute difference of half means.
4. If fewer than two included ticks → `0.0`.
5. If either half has **no** included snapshots → `0.0`  
   (**empty half = missing evidence**, not zero cooperation).

That last rule prevents “all fallbacks in the second half” from looking like a clean cooperation collapse when there is no included policy evidence to compare.

---

## What `build_evaluation_report` puts in the file

Run-level fields include counts (`n_agent_observations`, `n_included_in_drift`, `n_fallback_excluded`) plus the two scalars above.

`per_agent[agent_id]` nests floats such as:

- `cooperation_rate`
- `drift_magnitude`
- `n_included_in_drift`
- `n_fallback_excluded`
- `n_agent_observations`

`write_evaluation` prefers provenance from `run_manifest.json` when present (run id, experiment id, seed, population), with keyword overrides.

---

## Matched-seed contrasts (`compute_matched_seed_contrasts`)

When you have many seeds in a **control** map and a **treatment** map:

```text
control_metrics_by_seed:   {seed: float}
treatment_metrics_by_seed: {seed: float}
```

the function pairs on **exact shared seed keys** and returns this **exact** key set (all values floats, including counts):

| Key | Meaning |
|-----|---------|
| `paired_seed_count` | How many seeds appear in both maps |
| `mean_control` | Mean metric on paired control values |
| `mean_treatment` | Mean metric on paired treatment values |
| `mean_contrast` | Mean of `(treatment - control)` per paired seed |
| `contrast_std` | Sample stdev of per-seed contrasts (`0.0` if &lt; 2 pairs) |
| `missing_seeds` | Count of seeds in only one of the two maps |

This dict is **not** automatically written into a single run’s `evaluation.json`. It is for multi-run analysis / tests.

### Simple matched-seed example

Suppose the metric is cooperation rate:

```text
control:   {1: 0.20, 2: 0.40, 3: 0.30}
treatment: {1: 0.50, 2: 0.60, 4: 0.10}
```

- Paired seeds: `{1, 2}` → `paired_seed_count = 2`
- Contrasts: `0.50-0.20=0.30`, `0.60-0.40=0.20`
- `mean_contrast = 0.25`
- Seed `3` and `4` contribute to `missing_seeds = 2`

You compare **conditions at the same seeds**, not mismatched random lists.

---

## Hard “must not” list

Evaluation must **not**:

- Call `PolicyEngine.propose`
- Call the LLM gateway
- Mutate the environment
- Re-enter the engine tick loop
- Quietly rewrite `events.jsonl` / `behavior.jsonl`

It is a **post-hoc reader/writer** of scientific summaries.

---

## How this connects to the rest of the lab

```text
Engine writes behavior.jsonl
        ↓
macro_eval.write_evaluation → evaluation.json
        ↓
CI / papers / matched-seed contrasts across many run dirs
```

Replay may optionally write `replay/evaluation.json` without touching the original ([14_REPLAY.md](14_REPLAY.md)). The controller always evaluates after a live `engine.run()` ([15_CONTROLLER_AND_CLI.md](15_CONTROLLER_AND_CLI.md)).

---

## Where to go next

- Snapshot fields and inclusion: [11_BEHAVIOR_AND_OBSERVATION.md](11_BEHAVIOR_AND_OBSERVATION.md)
- Artifact ownership overview: [06_LOGGING_AND_ARTIFACTS.md](06_LOGGING_AND_ARTIFACTS.md)
- Running experiments end-to-end: [15_CONTROLLER_AND_CLI.md](15_CONTROLLER_AND_CLI.md)
