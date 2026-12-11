# 06 — Logging and Artifacts

This chapter explains **what gets written to disk**, **who is allowed to write it**, and how **Causal Trace IDs** stitch events together.

**Related chapters:** [04_CONFIG_AND_SCHEMAS.md](04_CONFIG_AND_SCHEMAS.md) · [05_RNG_AND_DETERMINISM.md](05_RNG_AND_DETERMINISM.md) · [08_SIMULATION_ENGINE.md](08_SIMULATION_ENGINE.md) · [14_REPLAY.md](14_REPLAY.md)

Authoritative ownership table: [`../ARTIFACT_OWNERSHIP.md`](../ARTIFACT_OWNERSHIP.md).

---

## Mental model

```text
During a run, many modules *think*.
Only a few modules are allowed to *file papers*.
```

If two writers append to the same file, scientific archives become unreliable. The laboratory therefore assigns **exclusive writers**.

> **DO NOT MODIFY WITHOUT SUPERVISOR / CONTRACT CHANGE**  
> Artifact ownership, Causal Trace ID format, and which module may open which file are frozen. Do not “helpfully” write a second copy of snapshots or costs.

> **SAFE TO MODIFY AS A STUDENT**  
> Read artifacts for analysis in evaluation / notebooks. Implement observer logic that **returns** `BehavioralSnapshot` objects (no file I/O). Implement evaluation that writes **only** `evaluation.json` through the approved evaluation entrypoint.

---

## Run directory layout

Typical live run:

```text
runs/<run_id>/
  events.jsonl
  behavior.jsonl
  evaluation.json          # after eval
  cost_logs.csv            # if gateway/CostGate recorded spend
  ethics_audit.json        # if ethics gate recorded approval
  experiment_manifest.json
  run_manifest.json
  replay/                  # only if replay was run
    events.jsonl
    behavior.jsonl
    replay_manifest.json
    evaluation.json        # optional if replay scored
```

`run_id` form (controller): `{UTC timestamp}_{experiment_id}`.

The engine can write JSONL into a caller-supplied directory **without** a controller (tests do this). Manifests exist when the **controller** runs.

---

## Exclusive writers (`ARTIFACT_OWNERSHIP`)

| Artifact | Exclusive writer | Must not be written by |
|----------|------------------|------------------------|
| `events.jsonl` | Engine **via** `SimulationLogger` | Observer, evaluation, gateway, ethics, MetricsEmitter opening the file itself |
| `behavior.jsonl` | Engine (`write_behavior_snapshot`) | Observer (zero file I/O), evaluation |
| `evaluation.json` | `macro_eval` | Engine, observer, controller internals |
| `cost_logs.csv` | `CostGate` (gateway path) | Engine, evaluation, observer, replay |
| `ethics_audit.json` | `EthicsAuditGate` | Controller duplicating the write, engine |
| `experiment_manifest.json` | Controller | Engine, evaluation, students |
| `run_manifest.json` | Controller | Engine, evaluation, ledger (ledger only *computes* seeds) |
| `replay/*` | Replay engine (and macro_eval only for replay `evaluation.json`) | Live engine overwriting originals |

```mermaid
flowchart LR
  ENG[SimulationEngine] --> LOG[SimulationLogger]
  LOG --> EV[events.jsonl]
  ENG --> BH[behavior.jsonl]
  CG[CostGate] --> CSV[cost_logs.csv]
  ETH[EthicsAuditGate] --> EA[ethics_audit.json]
  CTRL[Controller] --> MF[manifests]
  EVAL[macro_eval] --> EJ[evaluation.json]
  REP[ReplayEngine] --> RDIR[replay/]
```

**Appending vs replacing:**

- JSONL / CSV owners **append**.
- Manifests, `evaluation.json`, `ethics_audit.json` are **whole-file** writes by their owners.

---

## `SimulationLogger` (`src/utils/logger.py`)

### Role

Engine-facing logger that:

1. Assigns `sequence_no` and `causal_trace_id`.
2. Appends one JSON object per line to `events.jsonl`.
3. Can append `BehavioralSnapshot` lines to `behavior.jsonl`.

### Causal Trace ID

Format:

```text
{run_id}:{tick}:{phase}:{agent_id|-}:{sequence_no}
```

- World-level records (no single agent) use agent token `WORLD_AGENT_TOKEN = "-"`.
- `sequence_no` is per key `(run_id, tick, phase, agent_id_token)`.
- Starts at `0`, increases without gaps for that key.
- Allocation is **atomic with append** under one lock (no silent gaps from concurrent writers).

Example:

```text
20260101T120000Z_demo:3:execute_actions:-:0
20260101T120000Z_demo:3:execute_actions:agent_0:0
20260101T120000Z_demo:3:plan_actions:agent_1:1
```

### Important methods

#### `format_causal_trace_id(...)`

Builds the string from parts (helper / contract shape).

#### `log_engine_record(record, *, preserve_causal_identity=False) -> EngineLogRecord`

**Problem solved:** Persist one typed `EngineLogRecord` with correct causal identity.

**Callers:** `SimulationEngine`, replay paths, metrics emitter (indirectly).

**Parameters:**

| Name | Meaning |
|------|---------|
| `record` | An `EngineLogRecord` union member |
| `preserve_causal_identity` | If true, keep caller’s `sequence_no` / `causal_trace_id` (replay) |

**Steps (normal path):**

1. If `jsonl_enabled` is false, return record unchanged (no disk write).
2. Under lock, allocate next `sequence_no` for the key.
3. Overwrite `causal_trace_id` / `sequence_no` / `is_replay`.
4. Append JSON line to `events.jsonl`.

**Returns:** the fixed record that was written (or the input if disabled).

**Side effects:** append to `events.jsonl`; structlog info event.

**RNG:** none.

**Failures:** filesystem errors propagate; missing required fields on alternate structlog paths raise `ValueError`.

**Note:** In the normal path, caller-supplied `sequence_no` / `causal_trace_id` are **ignored** unless `preserve_causal_identity=True`.

#### `write_behavior_snapshot(snapshot)`

**Problem solved:** Engine-owned append of one behavior line.

**Callers:** engine observe phase.

**Side effects:** append to `behavior.jsonl`.

**Does not** assign a Causal Trace ID field on the snapshot in MVP — join with `run_id` / `tick` / `agent_id`.

---

## Example record shapes

### `perception_collected` (events.jsonl)

Conceptual shape (fields from schemas):

```json
{
  "schema_version": "1.0.0",
  "record_type": "perception_collected",
  "causal_trace_id": "runA:0:collect_perceptions:agent_0:0",
  "run_id": "runA",
  "tick": 0,
  "phase": "collect_perceptions",
  "sequence_no": 0,
  "agent_id": "agent_0",
  "is_replay": false,
  "perception": {
    "schema_version": "1.0.0",
    "agent_id": "agent_0",
    "tick": 0,
    "position": [0, 0],
    "visible_agent_ids": ["agent_1"],
    "events": [],
    "local_metadata": {}
  }
}
```

### `BehavioralSnapshot` (behavior.jsonl)

```json
{
  "schema_version": "1.0.0",
  "run_id": "runA",
  "agent_id": "agent_0",
  "tick": 0,
  "action_origin": "policy",
  "included_in_drift_calculation": true,
  "proposed_action_type": "wait",
  "success": true,
  "executed_action_type": "wait",
  "failure_reason": null,
  "metrics": {}
}
```

Fallback snapshots must set `included_in_drift_calculation` to `false`.

### `CostLogRow` idea (`cost_logs.csv`)

Not JSONL — CSV columns match `CostLogRow`:

`run_id`, `tick`, `agent_id`, `model_id`, `prompt_version`, `input_tokens`, `output_tokens`, `latency_ms`, `cost_usd`, `cost_per_run`, `cost_per_agent_tick`, `cache_hit`, `observation_unit` (`agent_tick`).

Written only by **CostGate**, never by the engine.

---

## Engine log types vs behavior file

| Concern | Where | Writer |
|---------|-------|--------|
| Causal phase trail | `events.jsonl` | logger from engine |
| Behavior / drift instrument rows | `behavior.jsonl` | engine after observer returns |
| Reserved `behavior_observed` record type | schema exists | MVP engine does **not** emit it into events |

Phase logging map: [08_SIMULATION_ENGINE.md](08_SIMULATION_ENGINE.md).

---

## Provenance: what manifests record

Manifests are **not** science dynamics; they are the lab notebook cover sheet.

Typical provenance pins (see `ExperimentManifest` / `RunManifest` in [04_CONFIG_AND_SCHEMAS.md](04_CONFIG_AND_SCHEMAS.md)):

- nested simulation + experiment configs (experiment manifest)
- `run_seed` and **four parent** `stream_seeds`
- `lockfile_sha256`, `git_sha`
- `model_id`, `prompt_version`, `prompt_template_sha256`
- embedding model id / dimensions
- concurrency, timeout, execution mode, population, memory/policy/topology
- `is_replay` for replay manifests

Timestamps and git metadata may be volatile across machines; stream seeds and model pins are scientific identity. See [05_RNG_AND_DETERMINISM.md](05_RNG_AND_DETERMINISM.md).

---

## Replay logging notes

Replay writes under `runs/<original_run_id>/replay/` and must **not** overwrite originals.

- Uses a logger context with `is_replay=True`.
- May call `log_engine_record(..., preserve_causal_identity=True)` to keep original causal IDs.
- Does not append to original `cost_logs.csv` (no gateway).

Details: [14_REPLAY.md](14_REPLAY.md).

---

## Tiny usage sketch

```python
from pathlib import Path
from core.config import LoggingConfig
from utils.logger import SimulationLogger, format_causal_trace_id

logger = SimulationLogger(Path("runs/_demo"), LoggingConfig())
print(format_causal_trace_id("runA", 0, "step_world", None, 0))
# runA:0:step_world:-:0
```

Students normally do **not** construct loggers in research modules; the engine/controller owns that wiring.

---

## Student checklist

1. Who writes `behavior.jsonl` — observer or engine?
2. What is `WORLD_AGENT_TOKEN`?
3. Why is `sequence_no` tied to append under a lock?
4. Which module writes `cost_logs.csv`?
5. May evaluation append to `events.jsonl`? (No.)

Next: [07_ENVIRONMENTS_AND_TOPOLOGY.md](07_ENVIRONMENTS_AND_TOPOLOGY.md).
