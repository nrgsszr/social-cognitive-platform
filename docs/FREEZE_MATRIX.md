# Formal Freeze Matrix and Step 1 Approval Gate

**STEP 1 = APPROVED**  
**Baseline date:** 2026-09-09  
**Authority:** These freeze documents (`ARCHITECTURE.md`, `CONTRACTS.md`, `DATA_FLOW.md`, `MODULE_DEPENDENCIES.md`, `ARTIFACT_OWNERSHIP.md`, `IMPLEMENTATION_PLAN.md`, this file) are the authoritative Step 1 baseline for all subsequent phases.

Step 2 (Foundation / Contracts) **may begin only after an explicit Step 2 implementation prompt**. This approval does **not** authorize writing production source, creating source files, or starting Phase 2 now.

This matrix is the short status index. Normative detail lives in the documents listed above.

Allowed statuses: **FROZEN** | **PROVISIONAL** | **OPEN**.

**Blocking?** `yes` means Step 2 must not start until a supervisor decision is recorded. `no` means the listed decision is enough to implement against.

---

## Freeze matrix

| Area | Status | Decision | Rationale | Blocking? |
|---|---|---|---|---|
| system boundary | FROZEN | Platform = cognition-blind discrete-tick laboratory. Students plug Memory / Planning / Observer / Evaluation against contracts. Live LLM providers, UIs, and open taxonomies are outside the MVP boundary. | Matches the laboratory purpose without overbuilding. | no |
| layer architecture | FROZEN | L0 contracts → L1 infrastructure → L2 environment → L3 engine → L4 cognition → L5 observer → L6 evaluation/replay (post-hoc) → L7 controller/CLI (composition edge). | Engine stays independently testable. Orchestration is not a kernel layer. | no |
| dependency direction | FROZEN | Downward-only library imports. Engine depends on protocols + `EnvironmentAdapter`, never concretes. Controller/CLI are the only composition root. | Prevents cognition/environment leakage. | no |
| AgentState ownership | FROZEN | Ground truth owned by the environment adapter. Engine may read via adapter APIs; policy/memory never receive writable `AgentState`. Memory is subjective recall, not truth. | Intent vs world vs recall must stay separable. | no |
| action contract | FROZEN | Closed union `MoveAction` / `SpeakAction` / `WaitAction`. Distinct `ExecutedAction`. `ActionResult` carries proposal, executed-or-none, origin, `FailureReason`. | Spec-mandated intent vs execution cut. | no |
| environment contract | FROZEN | Engine talks only to `EnvironmentAdapter`. Grid and graph adapters prove the port. Graph move = `(node_id, 0)` and topology adjacency or `ENVIRONMENT_REJECTION`. | Environment-agnostic kernel. | no |
| memory contract | FROZEN | `retrieve → MemoryContext`, `store(ExperienceRecord)`. No environment/gateway access. | Student 1 isolation. | no |
| planning/policy contract | FROZEN | **Planning** is the scientific module. **`PolicyEngine`** is the technical interface (`propose → ActionProposal`). Policy sees perception + memory only. Optional `propose_batch` is documented, not implemented. | Stops treating the protocol as the science. | no |
| observer contract | FROZEN | Read-only `observe → BehavioralSnapshot`. No I/O, no gateway, no state mutation. Fallback excluded from drift via flag, not by omitting rows. | Non-interventionist instrument. | no |
| RNG architecture | FROZEN | Four parent streams derived purely from `(run_seed, stream_name)`. One conceptual owner per stream. No reseeding mid-run. Topology must not consume placement or environment draws. See `ARCHITECTURE.md` § RNG. Randomized placement, if ever added, requires a dedicated initialization stream — not a fifth parent in MVP. | Matched-seed `Δs` is invalid if streams mix condition-dependent consumption. | no |
| simulation time | FROZEN | Discrete `tick` / `tick_index` in `0 .. max_ticks-1`. **No continuous simulated time. No `dt`.** `max_ticks` is run length in ticks, not “tick duration”. Wall-clock is operational only (`timeout_seconds` planning decision deadline, `duration_ms`, UTC stamps). | Spec “tick duration” was ambiguous; inventing `dt` would fake physics. | no |
| planning timeout (Option A) | FROZEN | `timeout_seconds` = per-agent decision deadline (capacity wait + sync `propose`). On expiry: `WaitAction` / `fallback` / `LLM_TIMEOUT`; phases 4–9 continue. Running sync `propose` is not killed; it keeps a run-scoped `max_concurrency` slot until return; late proposal discarded. Real gateway costs still counted. | Sync Protocol cannot be preemptively terminated in-thread. | no |
| configuration hierarchy | FROZEN | `SimulationConfig` = runtime. `ExperimentConfig` = scientific design. YAML → loaders → Pydantic only. Measurement mode freezes config. | Prevents dict-shaped config drift. | no |
| experiment identity | FROZEN | `experiment_id` + `condition_key` + per-seed `run_id`. Experimental unit = run (seed), not agent. | Required for matched-seed analysis. | no |
| provenance | FROZEN | `run_manifest.json` / `experiment_manifest.json` owned by the **controller (platform, Phase 8)**. Ledger computes stream seeds; controller records them. Git SHA, lockfile hash, model/prompt/embedding pins, schema/taxonomy versions. | Provenance is platform infrastructure, not Student 4 research code. | no |
| event model | FROZEN | Two taxonomies: eight `WorldEvent` types (world phenomena) vs `EngineLogRecord` (`events.jsonl`). Do not conflate. | Spec listed world events, not log schema. | no |
| replay semantics | FROZEN (what is supported) | Platform supports (1) event/state **reconstruction** and (2) **deterministic execution replay** from logged proposals + snapshots + logged order. **Stochastic experiment reproduction** is a **new seeded run**, not ReplayEngine. Exact replay of live-provider LLM runs is **not** guaranteed. See `ARCHITECTURE.md` § Replay. | Previous freeze overclaimed “re-run phases 4–8” without RNG/hidden-state analysis. | no |
| evaluation boundary | FROZEN | Post-hoc, run-level, sole writer of `evaluation.json`. Not in the cognition path. Student 4 **research** lives here. | Scientific unit of analysis. | no |
| controller boundary | FROZEN | Platform run orchestrator (Phase 8). Wires objects, ethics, dirs, manifests, one `engine.run()` per seed, then evaluation. **Must not** implement tick phases. **Must not** become a second engine. | Platform infrastructure, not Student 4. | no |
| CLI boundary | FROZEN | Phase 8 argv/YAML entry. No simulation logic. Engine remains usable without CLI. | Prevents logic leaking into `run_simulation.py`. | no |
| student ownership | FROZEN | S1 memory, S2 planning implementations, S3 observer/drift/golden. S4 evaluation **research** (`macro_eval`, `Δs`) only. Engine, controller, replay, provenance, ledger, logger, ethics, gateway, CLI, CI = **platform**. Student 4 may **use** those capabilities and does **not** own or define them. | Evaluation research is not laboratory kernel ownership. | no |
| data ownership | FROZEN | Exclusive writers per `ARTIFACT_OWNERSHIP.md`. Observer never writes files. | Dual-write would corrupt provenance. | no |
| versioning | FROZEN | `schema_version="1.0.0"` on top-level models; `taxonomy_version` on simulation config/manifest. Closed unions until post-MVP registries. | Replay and CI need pins. | no |
| error taxonomy | FROZEN | `FailureReason` seven values. Planning failures vs `INVALID_ACTION` / `ENVIRONMENT_REJECTION` / `EXECUTION_CONFLICT`. Fallback origin ≠ environmental failure. | Drift must not swallow environment errors. | no |
| implementation phase map | FROZEN | Step 1 freeze → Phase 2 contracts → 3 infra → 4 env → 5 engine → 6 students → 7 eval/replay/regression → 8 controller/CLI/CI/E2E → 9 audit. Controller is **not** Phase 5. | Restores the agreed sequence after the first freeze silently moved the controller into the engine phase. | no |
| initial placement | FROZEN | MVP default: deterministic, RNG-free placement. Randomized placement is **out of MVP** and may be introduced later only through a dedicated initialization RNG stream, never sequential leftover topology draws. | Topology treatments must not shift other subsystems’ randomness. | no |
| `conflict_resolution_rng` use | FROZEN | Derived and recorded; **reserved and unused** until a concrete architectural requirement exists. Occupancy is shuffle + sequential first arrival via `environment_rng`. | Spec named the stream and also specified `environment_rng` shuffle. Do not activate it speculatively. | no |
| Level-0 candidate / cooperation metric | PROVISIONAL | Level-0 three-candidate rule and `is_cooperative = successful speak` are smallest stand-ins, not validated social science. | Needed to freeze types; not a finding. | no to implement as documented; **yes** to treat as scientific truth |
| live providers / semantic cache / open registries | OPEN | Not in MVP. | Out of freeze scope. | no |

---

## STEP 1 APPROVAL GATE

### Status

**STEP 1 = APPROVED**

This Architecture & Contract Freeze is the authoritative baseline for all later work.

Step 2 may begin **only after** an explicit Step 2 implementation prompt is provided.  
**Do not begin Phase 2 now. Do not implement contracts yet. Do not create source files.**

### A. What is completely frozen?

- Cognition-blind engine; environment-agnostic adapter port; evaluation and replay outside the live causal chain.
- Shared contracts home (`core.schemas` / `core.config` / protocols).
- Closed action and world-event taxonomies; `FailureReason`; `ActionResult`/`ExecutedAction` split.
- Discrete-tick time model: `tick_index` / `tick`, `max_ticks`; **no `dt`**; **no continuous simulated time** unless a future architectural revision introduces it.
- Four parent RNG streams as a pure function of `(run_seed, stream_name)`; matched-seed isolation from condition parameters.
- `conflict_resolution_rng`: derived, recorded, **reserved and unused** until a concrete requirement exists.
- Deterministic, RNG-free initial placement as the MVP default. Randomized placement only later, via a dedicated initialization stream.
- Artifact exclusive writers; provenance owned by the **platform controller**.
- Implementation phase sequence exactly:

  ```
  Step 1 — Architecture & Contract Freeze
  Phase 2 — Foundation / Contracts
  Phase 3 — Infrastructure
  Phase 4 — Environment / Topology
  Phase 5 — Simulation Engine
  Phase 6 — Student Modules
  Phase 7 — Evaluation / Replay / Scientific Regression
  Phase 8 — Controller / CLI / CI / End-to-End Integration
  Phase 9 — Final Audit
  ```

- Engine independently usable without CLI; CLI contains no simulation logic; controller is not a second engine.
- Replay: (1) event/state reconstruction; (2) limited deterministic execution replay; (3) stochastic reproduction as a **new** experiment/run. **No** bit-for-bit claim for live-provider LLM runs.
- Students 1–3 software/scientific split; Planning vs `PolicyEngine` distinction.
- **Platform owns** engine, controller, replay, provenance, ledger, logger, ethics, gateway, CLI, CI. Student 4 **uses** evaluation, replay, provenance, controller, and other platform capabilities but does **not** own or define those platform components. Student 4 research software is `modules/evaluation/**`.

### B. What is provisional?

- Hierarchical child stream **names** if randomized placement is introduced in a future revision (must be dedicated; not hitchhiking).
- Scientific meaning of `cooperation_rate` / Level-0 scoring (implementation stand-ins, not validated social science).
- Completeness of future (non-MVP) adapters’ `snapshot_state()` for execution replay.
- Whether a future revision adds an optional `placement_mode` field (not required in MVP).

### C. What remains open?

- Runtime registries replacing closed unions (proposal §4.5).
- Semantic caching; live/paid LLM providers beyond a failing registry check.
- Prompt template file tree (MVP hashes `prompt_version`).
- Staffing: who physically types platform kernel files (not an architecture ownership question).
- Continuous simulated time / `dt` (out of MVP; needs a future architectural revision).
- Additional named **parent** RNG streams.
- Activating `conflict_resolution_rng` (needs a concrete requirement and a future revision).

### D. Which decisions required explicit supervisor approval? (now decided)

| Decision | Outcome |
|---|---|
| Platform vs Student 4 | **Approved:** platform owns infrastructure; Student 4 uses it and owns evaluation research only |
| Phase sequence | **Approved:** Step 1, Phases 2–9 exactly as listed above |
| Replay honesty | **Approved:** three modes as documented; no live-LLM bit-for-bit claim |
| Discrete time / no `dt` | **Approved** for MVP |
| Deterministic RNG-free placement | **Approved** as MVP default; random placement later only via dedicated stream |
| `conflict_resolution_rng` unused | **Approved:** reserved until a concrete requirement exists |

No further supervisor decisions are blocking Step 2 readiness. Step 2 itself still requires an explicit implementation prompt.

### E. Are there any architectural contradictions remaining?

**None that block the baseline.** Historical tensions and their resolutions:

| Former tension | Approved resolution |
|---|---|
| Bootstrap “Student 4 owns engine/controller/replay” | Platform owns them; Student 4 uses them |
| Controller in the engine phase | Controller is Phase 8 |
| “Re-run phases 4–8” casually | Reconstruction + logged-order execution replay; stochastic = new run |
| “Tick duration” | `tick_index` + `max_ticks`; no `dt` |
| Conflict stream vs shuffle | Shuffle on `environment_rng`; conflict stream reserved unused |
| Topology draws vs placement | Default placement RNG-free |

Documented non-contradictions (operational limits, not freezes to reopen):

- Occupancy uses shuffle + sequential first arrival, not `conflict_resolution_rng`.
- `duration_ms` is wall-clock; determinism tests exclude it.
- Exact execution replay is only as complete as `snapshot_state()`.

### F. Is the system ready to begin Step 2?

**YES**

Meaning:

1. Step 1 is closed and authoritative.
2. Phase 2 (Foundation / Contracts) is the next implementation phase when instructed.
3. **Do not start Phase 2 until an explicit Step 2 implementation prompt is provided.**

---

**This document records Step 1 approval. It does not start Phase 2.**
