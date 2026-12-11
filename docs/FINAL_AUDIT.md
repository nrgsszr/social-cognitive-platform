# Final Audit — Phase 1 MVP

**Auditor role:** Independent Principal Software Engineer / scientific-software auditor  
**Date:** 2026-09-10 (initial) · **Remediation update:** 2026-09-10  
**Scope:** Actual source under `src/`, `tests/`, `configs/`, against authoritative docs in `docs/`  
**Status:** Phase 9 remediations applied for the five headline FAILs + `SCHEMA_VERSION` unification. **Supervisor sign-off still required — this document does not declare final approval or a scientific freeze.**

**pytest (post-remediation):** `C:\Python313\python.exe -m pytest -q` → **164 passed**  
**mypy (post-remediation):** `mypy --python-version 3.13 src` → **Success: no issues found in 32 source files**

---

## Remediation changelog (FAIL → PASS)

| Prior FAIL | Resolution | Status |
|---|---|---|
| `cost_logs.csv` order / `cost_per_run` race; weakened double-run test | `CostGate` buffers observations and rewrites CSV in `(tick, agent_id, buffer_seq)` order with matching cumulatives; double-run no longer sorts or drops `cost_per_run` | **PASS** |
| Nested config mutability | Nested models frozen; `run_seeds` / `demographic_persona_attributes` are tuples with YAML coercion | **PASS** |
| `ActionResult` policy + planning `FailureReason` | Validator rejects all four planning failures under `action_origin="policy"`; parametrized regressions added | **PASS** |
| Reconstruction bypassed logger | `write_reconstruction_artifacts` emits via `SimulationLogger(..., is_replay=True)` with `preserve_causal_identity=True` | **PASS** |
| MockLLM `getstate` parent identity | `MockLLMProvider(parent_seed: int)` uses ledger `derive_stream_seed(run_seed, "mock_llm_rng")` only | **PASS** |
| Dual `SCHEMA_VERSION` (prior WARNING elevated in remediation) | Single authority in `core.constants`; config/schemas re-export via `import … as …` | **PASS** |

---

## Scoreboard summary (post-remediation)

| Section | PASS | FAIL | WARNING |
|---|---:|---:|---:|
| 1. Contract integrity | 8 | 0 | 1 |
| 2. Architectural decoupling | 8 | 0 | 1 |
| 3. Randomness | 3 | 0 | 0 |
| 4. Determinism | 1 | 0 | 1 |
| 5. Scientific validity | 7 | 0 | 1 |
| 6. Artifact ownership | 7 | 0 | 1 |
| 7. Replay | 8 | 0 | 1 |
| 8. Ethics | 2 | 0 | 1 |
| 9. Configuration | 9 | 0 | 1 |
| 10. Topology | 5 | 0 | 0 |
| 11. Test quality | 2 | 0 | 3 |
| **TOTAL** | **60** | **0** | **11** |

---

## 1. Contract integrity

| # | Requirement | Verdict |
|---|---|---|
| 1.1 | Shared contracts once | **PASS** (`SCHEMA_VERSION` in `core.constants`) |
| 1.2 | Pydantic v2 | **PASS** |
| 1.3 | Discriminated unions | **PASS** |
| 1.4 | No internal `dict[str, Any]` | **PASS** |
| 1.5 | Proposal ≠ Executed | **PASS** |
| 1.6 | ActionResult invariants (incl. policy ≠ planning failures) | **PASS** |
| 1.7 | FailureReason closed | **PASS** |
| 1.8 | schema_version propagation | **PASS** |

**WARNING — boundary `Any` at JSON parse edges** (`logger`, `macro_eval`, `replay` load paths). Keep confined to I/O boundaries.

---

## 2. Architectural decoupling

All eight checks **PASS**. Soft **WARNING**: `Level0BaselinePolicy` encodes perception-based move heuristics (CONTRACTS-allowed; not environment access).

---

## 3. Randomness

All three checks **PASS**. MockLLM parent identity is the ledger integer (prior WARNING closed).

---

## 4. Determinism

**PASS** — Independent double-run smoke now requires row-for-row `cost_logs.csv` equality after excluding only `latency_ms` and run_id timestamp portion; asserts `(tick, agent_id)` ordering without sorting the fixture.

**WARNING — `causal_trace_id` still fully stripped** in `_strip_volatile_event` because it embeds `run_id`. Prefer normalizing the run_id prefix instead of dropping the field (retained from initial audit; not a FAIL).

---

## 5. Scientific validity

All seven checks **PASS**.

**WARNING —** `test_double_run_determinism_distinct_from_scientific_regression` remains a file-existence tautology.

---

## 6. Artifact ownership

All seven exclusive writers **PASS**, including reconstruction events via logger.

**WARNING —** reconstruction still writes `replay/behavior.jsonl` through `SimulationLogger.write_behavior_snapshot` (correct owner path). Prior direct-open path removed.

---

## 7. Replay

All eight checks **PASS**.

**WARNING —** original-artifact fingerprint remains a filename allowlist (not a full tree hash). Causal-trace preservation now covered for reconstruction logger path; execution-replay ID equality assertions can still be strengthened.

---

## 8. Ethics

Both checks **PASS**.

**WARNING —** YAML `ethics_audit_approved: true` without producing `ethics_audit.json` remains possible (boolean gate only).

---

## 9. Configuration

All nine checks **PASS** (deep freeze + immutable seed/demographic tuples).

**WARNING —** no checked-in lockfile; documented pyproject-dependencies fallback remains.

---

## 10. Topology

All five checks **PASS**.

---

## 11. Test quality

| # | Requirement | Verdict |
|---|---|---|
| 11.1 | Full pytest green | **PASS** (164) |
| 11.2 | Double-run does not mask cost CSV | **PASS** |

**WARNING —** golden scientific dataset still regenerated from the same generator that encodes ground truth (circularity risk mitigated by explicit tolerance/metric tests).  
**WARNING —** default host `python` may be &lt;3.10; CI/README require 3.10+.  
**WARNING —** `tests/test_import_graph.py` now exists; matrix is representative, not exhaustive of every MODULE_DEPENDENCIES cell.

---

## Changed files (remediation)

- `src/core/constants.py` **(new)**
- `src/core/config.py`
- `src/core/schemas.py`
- `src/core/gateway.py`
- `src/core/controller.py`
- `src/modules/replay/replay_engine.py`
- `tests/test_contracts.py`
- `tests/test_infrastructure.py`
- `tests/test_modules.py`
- `tests/test_replay.py`
- `tests/test_import_graph.py` **(new)**
- `docs/FINAL_AUDIT.md` (this file)

No unrelated architectural redesign. Ownership of `cost_logs.csv` remains Gateway/CostGate. Engine still does not import gateway. Measurement mode remains cache-disabled.

---

## Intentionally retained WARNINGs

1. JSON boundary `Any`  
2. Level-0 perception move heuristics  
3. Double-run strips full `causal_trace_id` rather than normalizing run_id prefix  
4. Tautological “distinct suites” test  
5. Reconstruction/original fingerprint allowlist  
6. Ethics boolean without mandatory audit file  
7. No real lockfile checked in  
8. Golden generator circularity  
9. Local interpreter &lt;3.10 risk  
10. Import-graph suite not exhaustive of every matrix cell  
11. (optional) execution-replay causal ID equality could be asserted more directly  

---

## Readiness note (for supervisor)

Headline FAILs from the independent audit are remediated and covered by regressions. **Do not treat this update as final Phase 9 approval or as a declaration that the platform is scientifically frozen** — that decision remains with the supervisor.
