# Artifact Ownership

**Status:** **STEP 1 = APPROVED** — authoritative baseline (2026-09-09). No two components may independently write the same artifact. Readers are unrestricted. Manifests and controller orchestration are **platform** ownership; Student 4 may use provenance and evaluation outputs but does not own platform writers.

Run directory: `runs/<run_id>/` where `run_id = {UTC timestamp}_{experiment_id}`.

The engine can write JSONL into a caller-supplied directory **without** a controller (implementation Phase 5 tests). Manifests exist only when the **controller** (Phase 8, platform) runs.

“Phase N” in the table below means **engine tick-phase**, not the implementation plan.

---

## 1. Exclusive writers

| Artifact | Owner / writer | When written | Must not be written by |
|---|---|---|---|
| `events.jsonl` | Simulation engine **via** structured logging infrastructure (`utils.logger`) | Every tick, engine phases 1–6 and 8–9, plus `execution_order` / `state_snapshot` | Observer, evaluation, gateway, ethics, student modules, MetricsEmitter opening the file itself |
| `behavior.jsonl` | Simulation engine, serializing `BehavioralSnapshot` objects returned by `observer.observe()` | Engine tick-phase 7 | `BehaviorObserver` (zero file I/O), evaluation, logger helpers invoked from observer |
| `evaluation.json` | `modules/evaluation/macro_eval.py` only (Student 4 research) | Once, after the final tick’s `emit_metrics()`; invoked by tests (Phase 7) or controller (Phase 8) | Engine, observer, controller internals, gateway, replay overwriting the original |
| `cost_logs.csv` | LLM Gateway / `CostGate` | On each LLM observation unit (agent-tick planning call) | Engine, evaluation, observer, replay |
| `ethics_audit.json` | `EthicsAuditGate` | On `record_audit_approval(...)`, after the run directory exists | Controller duplicating the write, engine |
| `experiment_manifest.json` | `ExperimentController` (**platform**, Phase 8) | After run directory creation, before engine start | Engine, evaluation, Student 4 |
| `run_manifest.json` | `ExperimentController` (**platform**, Phase 8) | Created before engine start; `ended_at_utc` patched by the **same** controller at completion | Engine, evaluation, ledger (ledger only *provides* stream seeds), Student 4 |

---

## 2. Ownership rules

1. **Single writer process role.** Even if two Python functions technically could dump JSON, only the owner module is allowed to. Tests may read; tests must not become a second production writer.

2. **MetricsEmitter is not a file owner.** `JsonlMetricsEmitter.emit` calls the logger. The logger/engine pipeline appends `metrics_emitted` records to `events.jsonl`. The emitter must not `open("events.jsonl")`.

3. **Observer is not a file owner.** It returns snapshots. If an observer implementation writes disk, it violates the non-interventionist constraint and this table.

4. **Gateway does not write `events.jsonl`.** Cost and token fields go to `cost_logs.csv`. Engine may copy `duration_ms` / `cost_usd` into metrics log records by asking CostGate for in-memory totals, not by writing CSV itself.

5. **Ethics gate does not write manifests.** It may update in-memory `ExperimentConfig` flags (`ethics_audit_approved`, `ethics_audit_reference`) and write `ethics_audit.json` only.

6. **Controller does not write evaluation.** It calls `macro_eval.write_evaluation(run_dir) -> Path`. Until Phase 8, tests call that function themselves.

7. **Appending vs replacing.** JSONL/CSV owners append. Manifests and `evaluation.json` and `ethics_audit.json` are whole-file writes. Only the owner may append or replace.

8. **End-time patch.** `run_manifest.json` `ended_at_utc` is still controller-owned. Do not split “start writer” and “end writer” across modules. The engine never writes this file.

9. **Controller vs engine.** Engine owns JSONL. Controller owns manifests. Evaluation owns `evaluation.json`. Replay owns only the `replay/` tree.

---

## 3. Replay artifacts (separate tree, same ownership pattern)

Replay **never overwrites** original files.

Directory: `runs/<original_run_id>/replay/`

| Artifact | Writer |
|---|---|
| `replay/events.jsonl` | Replay engine via logger (new logger context, `is_replay=true`) |
| `replay/behavior.jsonl` | Replay engine (same serialization path as live engine tick-phase 7) |
| `replay/replay_manifest.json` | Replay engine (**platform**; a `RunManifest` with `is_replay=True`; **not** the original `run_manifest.json`) |
| `replay/evaluation.json` | `macro_eval.py` if replay asks it to score the replay directory | 

Original `evaluation.json`, `events.jsonl`, `behavior.jsonl`, manifests, `cost_logs.csv` remain byte-stable. Replay does not call the gateway, so it does not append `cost_logs.csv`.

`replay_manifest.json` is a new artifact, not a second writer of `run_manifest.json`.

---

## 4. Non-run artifacts

| Artifact | Owner | Notes |
|---|---|---|
| `data/golden_datasets/drift_calibration_v1/trajectories.jsonl` | `golden_dataset_generator.py` | Not a simulation run artifact |
| `data/golden_datasets/drift_calibration_v1/manifest.json` | `golden_dataset_generator.py` | |
| `configs/*.yaml` | Humans / Phase 2 contract bootstrap | Validated by loaders; not rewritten at runtime |

---

## 5. Causal trace vs files

Causal Trace IDs live **inside** `events.jsonl` records (and are preserved on corresponding replay records). They are not a separate artifact. `sequence_no` is logger state, not a file.

`behavior.jsonl` lines are snapshots and do not need a duplicate causal trace field in the MVP (`run_id`, `tick`, `agent_id` are enough to join). Do not add a second writer “to attach trace IDs” to snapshots.

---

## 6. Failure: dual-write scenarios to reject in review

- Observer dumping snapshots “for convenience”
- Engine writing `evaluation.json` summaries at tick end
- `macro_eval` appending metrics into `events.jsonl`
- Gateway logging costs into `events.jsonl` as a second cost SSOT
- Controller writing `ethics_audit.json` in addition to the gate
- Engine writing `run_manifest.json` because “it knows the seeds”
- Student 4 writing manifests because evaluation needs provenance
- Two processes writing `run_manifest.json`

Stream seeds: ledger **computes**, controller **records** them in `run_manifest.json` (Phase 8). Engine tests may record seeds in memory/assertions without writing the manifest.

---

## 7. Read permissions (non-exclusive)

| Reader | May read |
|---|---|
| `macro_eval.py` | `behavior.jsonl`, `events.jsonl`, `run_manifest.json`, `experiment_manifest.json`, `cost_logs.csv` (read) |
| Replay | original `events.jsonl`, `run_manifest.json` |
| CI determinism tests | all run files except they ignore timestamp/git metadata |
| Scientific regression | golden dataset + observer in-memory; may read a fixture `evaluation.json` |
| Ethics controller | `ethics_audit.json` if present; primary check is `ExperimentConfig` fields |
