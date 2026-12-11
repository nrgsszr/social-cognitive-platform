# 19 — Glossary

Alphabetical beginner definitions for terms used in this laboratory.

---

**action** — Something an agent *intends* or *executes*: in Phase 1, only `move`, `speak`, or `wait`.

**action origin** — Field `action_origin` on results/snapshots: `"policy"` if the proposal came from `PolicyEngine.propose`, or `"fallback"` if the engine synthesized a wait after a planning failure/timeout.

**action taxonomy** — The closed set of legal action types (`move` / `speak` / `wait`). You cannot invent a fourth type in Phase 1.

**ActionProposal** — Frozen schema union of intended actions (`MoveAction` | `SpeakAction` | `WaitAction`).

**ActionResult** — Outcome object pairing proposal, executed-or-none, origin, success, and optional `FailureReason`. This is the Phase-1 “Outcome” (there is no separate `Outcome` class).

**adapter** — Concrete implementation of a port. Example: `GraphWorldAdapter` implements `EnvironmentAdapter`.

**agent** — One simulated actor with an id such as `agent_0`.

**AgentState** — Ground-truth world state for an agent (owned by the environment adapter).

**artifact** — A file produced by a run (`events.jsonl`, manifests, `evaluation.json`, …).

**async** — Python functions defined with `async def` that can pause at `await` while waiting.

**behavior snapshot** — `BehavioralSnapshot`: a read-only measurement of one agent’s state–action pair for one tick.

**cache** — In the gateway, an exact-match store of prior LLM responses (exploration mode only).

**causal trace ID** — Logger identity string `{run_id}:{tick}:{phase}:{agent_id|-}:{sequence_no}` linking event records.

**CI** — Continuous Integration: automated tests on push/PR (here, GitHub Actions).

**composition root** — Place that constructs and wires the object graph (`ExperimentController`, or test helpers).

**contract** — Frozen agreement about data shapes, phase order, ownership, or dependency rules.

**controller** — `ExperimentController`: platform orchestrator for ethics, manifests, wiring, seed loop, evaluation call.

**cost gate** — `CostGate`: enforces budget and writes deterministic `cost_logs.csv`.

**dataclass** — `@dataclass` helper for simple data-holding classes (sometimes `frozen=True`).

**determinism** — Same scientific inputs produce the same scientific outputs.

**dependency injection** — Passing collaborators into a constructor instead of hard-coding them inside.

**dependency inversion** — High-level code depends on abstractions (Protocols), not concrete student classes.

**environment** — World physics layer accessed through `EnvironmentAdapter`.

**enum** — Closed set of named constants (example: `FailureReason`).

**evaluation** — Post-hoc scoring that writes `evaluation.json` (`macro_eval`).

**execution mode** — `exploration` (may cache) or `measurement` (must not cache).

**ExecutedAction** — What the world actually applied; distinct from `ActionProposal`.

**fallback** — Engine-synthesized wait used when planning fails/times out; marked `action_origin="fallback"`.

**frozen model** — Pydantic/dataclass object that cannot be mutated in place after creation.

**Future** — Handle for a result that may still be computing (`concurrent.futures.Future`).

**gateway** — `LLMGateway`: sole door for LLM calls, retries, cache policy, and cost recording.

**hash** — Fingerprint of data; this lab uses SHA-256 for seeds and provenance.

**JSONL** — Text file where each line is one JSON object.

**ledger** — `core.ledger`: pure derivation of named RNG stream seeds from `run_seed`.

**manifest** — Provenance JSON (`experiment_manifest.json`, `run_manifest.json`, replay manifest).

**matched-seed contrast** — Paired comparison of control vs treatment metrics on the same seeds (`Δs`).

**measurement mode** — Execution mode that forbids LLM response caching for scientific purity.

**memory engine** — Module implementing `retrieve` / `store` behind `MemoryEngine`.

**mock** — Deterministic stand-in (MockLLM, mock vector memory, test doubles).

**mypy** — Static type checker that reads type hints.

**observer** — `BehaviorObserver`: measures behavior without intervening.

**perception** — Agent-local view of the world for one tick (`Perception`).

**phase** — One of the nine ordered engine steps inside a tick.

**planning** — Scientific process of choosing an action; technically exposed as `PolicyEngine`.

**policy** — Object implementing `PolicyEngine.propose`.

**port** — Abstract interface (usually a `Protocol`) that a layer depends on.

**Protocol** — `typing.Protocol`: structural interface (“has these methods”).

**provenance** — Recorded metadata that explains how a run was produced (seeds, git SHA, lockfile hash, pins).

**Pydantic** — Validation library; `BaseModel` powers configs and schemas here.

**replay** — Reconstruction or logged-order re-execution from artifacts; not live-LLM bit reproduction.

**RNG** — Random-number generator; here, named streams derived from seeds.

**run** — One simulation execution for one `run_seed`, writing one run directory.

**schema** — Typed data contract model (often Pydantic) for runtime objects and records.

**seed** — Integer that initializes a pseudorandom stream (`run_seed`, stream seeds).

**semaphore** — Concurrency limiter (`asyncio.Semaphore` for planning slots).

**single-flight** — Cache pattern where concurrent identical requests share one in-flight provider call.

**taxonomy** — Closed vocabulary (actions, world events, failure reasons).

**thread** — Concurrent line of execution; used to run sync `propose` under a deadline.

**tick** — Discrete time index `0 .. max_ticks-1`.

**topology** — Graph structure among agents (complete, ring lattice, Erdős–Rényi, small-world).

**validation** — Checking legality: Pydantic field rules, or environment `validate_action`.

**WorldEvent** — Environment phenomenon nested in perceptions (8 closed types); not an `events.jsonl` line.

**EngineLogRecord** — One typed line schema for `events.jsonl`.

---

For file locations of these ideas, see [20_FILE_BY_FILE_REFERENCE.md](20_FILE_BY_FILE_REFERENCE.md).
