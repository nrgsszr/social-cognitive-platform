# Student Guide — Generative Societies Simulation Laboratory

**Documentation verified against scientific freeze: 2026-09-10**

Verification covered current source names and signatures; frozen architecture and contracts; RNG ownership; artifact ownership; Phase 5 (engine) Option A timeout semantics; replay semantics; evaluation inclusion/exclusion rules; and controller/CLI behavior.

**If the student guide and authoritative frozen documents ever disagree, the frozen documents win.**

---

Welcome. This folder is a **beginner-friendly tutorial and reference manual** for students who will develop research modules (memory, planning, behavior observation, evaluation) for this platform.

You only need **basic Python** to start (variables, `if`, loops, lists/dicts, simple functions, basic classes). Later chapters teach the advanced ideas this repository uses. When you see an unfamiliar term (for example **Protocol**, **Pydantic**, **async**, **semaphore**), check [01_PYTHON_CONCEPTS_YOU_NEED.md](01_PYTHON_CONCEPTS_YOU_NEED.md) or [19_GLOSSARY.md](19_GLOSSARY.md) before continuing.

---

## Five-stage learning path

Follow these stages in order. Details and self-check questions also appear in [00_START_HERE.md](00_START_HERE.md).

### Stage 1 — Learn the Python concepts needed here

| | |
|---|---|
| **Reading** | [01_PYTHON_CONCEPTS_YOU_NEED.md](01_PYTHON_CONCEPTS_YOU_NEED.md) |
| **Difficulty** | Beginner |
| **Goals** | Understand type hints, Pydantic, `Protocol`, frozen models, async vs sync, and threads/locks/semaphores *conceptually* |

**Ready to continue when you can explain (in your own words):** what a type hint is for; why frozen models reject in-place mutation; what a Protocol means (“has these methods”); why `propose` can be sync while `gateway.complete` is async.

**Self-check**

1. What is the difference between a list and a tuple in everyday use here?
2. What does `frozen=True` on a Pydantic model prevent?
3. If two classes both have a `retrieve` method, why might the engine accept either without inheriting from a shared base class?
4. What is a semaphore for, at a high level?
5. Does a type hint change how Python runs the program by itself?

### Stage 2 — Understand architecture and contracts

| | |
|---|---|
| **Reading** | [02](02_BIG_PICTURE_ARCHITECTURE.md)–[08](08_SIMULATION_ENGINE.md) (as needed; do not skip 02, 05, 06, 08) |
| **Difficulty** | Intermediate |
| **Goals** | Ports vs implementations; dependency direction; RNG ownership; artifact ownership; the nine-phase engine |

**Ready to continue when you know:** who may write `events.jsonl` vs `evaluation.json`; why modules must not share one global RNG; that the engine calls Protocols, not concrete student class names.

**Self-check**

1. What is a “port” vs an “adapter” in this lab?
2. May memory import the environment package? Why or why not?
3. Name the four parent RNG streams. Which one is reserved unused in MVP?
4. Who writes `behavior.jsonl` — the observer or the engine?
5. List the nine engine phases in order.

### Stage 3 — Trace one simulation end-to-end

| | |
|---|---|
| **Reading** | [16_END_TO_END_EXECUTION_TRACE.md](16_END_TO_END_EXECUTION_TRACE.md) (jump back to earlier chapters when stuck) |
| **Difficulty** | Intermediate |
| **Goals** | Follow CLI → controller → engine → modules → artifacts → evaluation/replay |

**Ready to continue when you can narrate one tick** without looking at the phase list.

**Self-check**

1. Who creates the `SimulationEngine` in a normal CLI run?
2. Who chooses an action (intent)?
3. Who decides whether a move is legal in the world?
4. Who writes each of: `events.jsonl`, `behavior.jsonl`, `evaluation.json`, `cost_logs.csv`, manifests?
5. Does replay call the policy again?

### Stage 4 — Study your assigned module

| Role | Reading | Prerequisites |
|------|---------|---------------|
| Memory (Student 1) | [09](09_MEMORY_MODULES.md), [17](17_HOW_TO_ADD_A_NEW_MODULE.md) §A | Stages 1–3; schemas for `ExperienceRecord` / `MemoryContext` |
| Planning (Student 2) | [10](10_PLANNING_MODULES.md), [12](12_GATEWAY_AND_MOCK_LLM.md) if LLM, [17](17_HOW_TO_ADD_A_NEW_MODULE.md) §B | Stages 1–3; action taxonomy |
| Behavior (Student 3) | [11](11_BEHAVIOR_AND_OBSERVATION.md), [17](17_HOW_TO_ADD_A_NEW_MODULE.md) §C | Stages 1–3; fallback exclusion rule |
| Evaluation (Student 4) | [13](13_EVALUATION.md), optionally [14](14_REPLAY.md) | Stages 1–3; inclusion/exclusion; run = experimental unit |

| | |
|---|---|
| **Difficulty** | Intermediate |
| **Goals** | Know your Protocol methods, allowed/forbidden imports, and what you must not write to disk |

**Self-check (pick your role)**

1. What Protocol methods must you implement?
2. Name two imports that are forbidden for your role.
3. Does your module own any run artifact file?
4. Where does RNG belong for your role (usually: nowhere, or only via gateway for LLM policies)?
5. What frozen rule would break if you “just write a debug JSONL from your module”?

### Stage 5 — Implement one safe exercise

| | |
|---|---|
| **Reading** | [17_HOW_TO_ADD_A_NEW_MODULE.md](17_HOW_TO_ADD_A_NEW_MODULE.md), [18_HOW_TO_RUN_TESTS_AND_DEBUG.md](18_HOW_TO_RUN_TESTS_AND_DEBUG.md) |
| **Difficulty** | Intermediate |
| **Goals** | Ship a tiny module behind the correct Protocol **without** changing frozen contracts |

**Safe exercise examples (do not require contract changes)**

- A tiny deterministic `MemoryEngine` (e.g. keep last *k* experiences per agent)
- An `AlwaysWait`-style `PolicyEngine` (no gateway)
- An observer that adds one extra **metric float** but still writes **no files**

Wire via tests / direct `SimulationEngine` construction first. Extending `memory_type` / `policy_type` YAML enums needs supervisor/contract approval.

**Ready to submit when:** checklist in chapter 17 is green; relevant pytest passes; you did not edit engine/schemas/ledger/artifact ownership.

**Self-check**

1. Did you implement the Protocol exactly (names + signatures)?
2. Did you avoid importing private `_`-prefixed helpers from reference modules as if they were APIs?
3. Did you avoid writing run artifacts from your module?
4. Is your module deterministic (or does randomness go only through approved streams)?
5. Would a supervisor see any frozen-file diff besides your module + tests?

---

## Chapter index (all files)

| # | Chapter | File |
|---|---------|------|
| 0 | Start here | [00_START_HERE.md](00_START_HERE.md) |
| 1 | Python concepts you need | [01_PYTHON_CONCEPTS_YOU_NEED.md](01_PYTHON_CONCEPTS_YOU_NEED.md) |
| 2 | Big-picture architecture | [02_BIG_PICTURE_ARCHITECTURE.md](02_BIG_PICTURE_ARCHITECTURE.md) |
| 3 | Repository tour | [03_REPOSITORY_TOUR.md](03_REPOSITORY_TOUR.md) |
| 4 | Config and schemas | [04_CONFIG_AND_SCHEMAS.md](04_CONFIG_AND_SCHEMAS.md) |
| 5 | RNG and determinism | [05_RNG_AND_DETERMINISM.md](05_RNG_AND_DETERMINISM.md) |
| 6 | Logging and artifacts | [06_LOGGING_AND_ARTIFACTS.md](06_LOGGING_AND_ARTIFACTS.md) |
| 7 | Environments and topology | [07_ENVIRONMENTS_AND_TOPOLOGY.md](07_ENVIRONMENTS_AND_TOPOLOGY.md) |
| 8 | Simulation engine | [08_SIMULATION_ENGINE.md](08_SIMULATION_ENGINE.md) |
| 9 | Memory modules | [09_MEMORY_MODULES.md](09_MEMORY_MODULES.md) |
| 10 | Planning modules | [10_PLANNING_MODULES.md](10_PLANNING_MODULES.md) |
| 11 | Behavior and observation | [11_BEHAVIOR_AND_OBSERVATION.md](11_BEHAVIOR_AND_OBSERVATION.md) |
| 12 | Gateway and Mock LLM | [12_GATEWAY_AND_MOCK_LLM.md](12_GATEWAY_AND_MOCK_LLM.md) |
| 13 | Evaluation | [13_EVALUATION.md](13_EVALUATION.md) |
| 14 | Replay | [14_REPLAY.md](14_REPLAY.md) |
| 15 | Controller and CLI | [15_CONTROLLER_AND_CLI.md](15_CONTROLLER_AND_CLI.md) |
| 16 | End-to-end execution trace | [16_END_TO_END_EXECUTION_TRACE.md](16_END_TO_END_EXECUTION_TRACE.md) |
| 17 | How to add a new module | [17_HOW_TO_ADD_A_NEW_MODULE.md](17_HOW_TO_ADD_A_NEW_MODULE.md) |
| 18 | How to run tests and debug | [18_HOW_TO_RUN_TESTS_AND_DEBUG.md](18_HOW_TO_RUN_TESTS_AND_DEBUG.md) |
| 19 | Glossary | [19_GLOSSARY.md](19_GLOSSARY.md) |
| 20 | File-by-file reference | [20_FILE_BY_FILE_REFERENCE.md](20_FILE_BY_FILE_REFERENCE.md) |

---

## Authoritative freeze documents

- [`../ARCHITECTURE.md`](../ARCHITECTURE.md)
- [`../CONTRACTS.md`](../CONTRACTS.md)
- [`../FREEZE_MATRIX.md`](../FREEZE_MATRIX.md)
- [`../DATA_FLOW.md`](../DATA_FLOW.md)
- [`../MODULE_DEPENDENCIES.md`](../MODULE_DEPENDENCIES.md)
- [`../ARTIFACT_OWNERSHIP.md`](../ARTIFACT_OWNERSHIP.md)
- [`../IMPLEMENTATION_PLAN.md`](../IMPLEMENTATION_PLAN.md)
- [`../FINAL_AUDIT.md`](../FINAL_AUDIT.md)

## Safety labels you will see

> **SAFE TO MODIFY AS A STUDENT**  
> Areas where student research modules live (under clear Protocol contracts).

> **DO NOT MODIFY WITHOUT SUPERVISOR / CONTRACT CHANGE**  
> Frozen platform areas: engine phases, RNG ownership, artifact writers, schemas, dependency direction, replay semantics, and related contracts.

> **KNOWN MVP LIMITATION — DO NOT “FIX” WITHOUT SUPERVISOR REVIEW**  
> Accepted platform limits (see [00_START_HERE.md](00_START_HERE.md)); passing tests does not authorize changing them.

Passing tests is necessary but **not sufficient** to change frozen architecture.
