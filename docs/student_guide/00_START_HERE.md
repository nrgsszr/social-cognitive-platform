# 00 — Start Here

## What this laboratory is

**Generative Societies Simulation Laboratory** (package name: `generative-agents-lab`) is a research platform for studying **multi-agent societies** where agents may plan with the help of language models (LLMs).

The platform is designed as a **laboratory**, not a video game and not a chatbot UI.

Its job is to:

1. Run many agents for a fixed number of discrete time steps (**ticks**).
2. Keep the **world rules** separate from the **thinking rules**.
3. Record everything important for later evaluation and scientific comparison.
4. Let students plug in new **memory**, **planning**, **behavior observation**, and **evaluation** modules without rewriting the laboratory kernel.

Authoritative one-line description from the repository README:

> Cognition-blind discrete-tick multi-agent simulation laboratory (Phase 1 MVP).

**Cognition-blind** means: the simulation engine does **not** know *how* an agent remembers or plans. It only calls standard interfaces (taught as `Protocol` in [01_PYTHON_CONCEPTS_YOU_NEED.md](01_PYTHON_CONCEPTS_YOU_NEED.md)).

**Discrete-tick** means: time advances in integer steps `0, 1, 2, …`, not as continuous seconds. There is **no** `dt` field.

---

## What problem it solves

Imagine you want to answer scientific questions like:

- Do different memory designs change how agents cooperate?
- Does a Level-0 baseline planner behave differently from an LLM-mediated planner?
- If two runs use the same seed but different memory types, what is the difference in outcomes (`Δs`)?

To answer those questions fairly, you need:

- a fixed causal order of steps each tick
- controlled randomness (**determinism** — same scientific inputs → same scientific outputs)
- clear ownership of log files
- frozen interfaces so modules are comparable

This repository provides that laboratory scaffolding.

---

## Core vocabulary (first pass)

### Agent

An **agent** is one simulated actor identified by a string id such as `agent_0`.

Agents:

- occupy a position in an environment
- receive a **perception** (what they can “see”)
- retrieve memory
- propose an action (move / speak / wait)
- may succeed or fail when the world validates and executes that action

Agents do **not** own the ground-truth world. The **environment adapter** owns ground truth (`AgentState`).

### Environment

An **environment** is the world physics layer:

- where agents stand
- which moves are legal
- who can speak to whom
- how occupancy conflicts are resolved

Students usually talk to the world only through the `EnvironmentAdapter` interface. Planning and memory must **not** import environment code.

### Tick

A **tick** is one discrete simulation step with index `tick` in `0 .. max_ticks-1`.

Each tick runs a **fixed 9-phase loop** inside `SimulationEngine` (see [08_SIMULATION_ENGINE.md](08_SIMULATION_ENGINE.md)).

Wall-clock time (`timeout_seconds`, `duration_ms`) is operational only. It is **not** simulated physics time.

### Simulation run

A **run** is one complete simulation for one **seed** (`run_seed`), writing artifacts into one directory:

```text
runs/<UTC_timestamp>_<experiment_id>/
```

The scientific experimental unit is the **run (seed)**, not a single agent.

### Planning

**Planning** is the scientific module that decides what an agent *intends* to do.

Technically, planning implements the `PolicyEngine` interface method:

```text
propose(agent_id, perception, memory, tick) -> ActionProposal
```

`PolicyEngine` is a frozen platform interface. Your planning *science* lives behind that interface.

### Memory

**Memory** is subjective recall: what the agent believes it experienced.

It implements `MemoryEngine`:

- `retrieve(...)` → `MemoryContext`
- `store(ExperienceRecord)`

Memory is **not** ground truth. Rejected moves and successful waits can both become memories.

### Behavior observation

A **behavior observer** measures what happened without changing the world.

It implements `BehaviorObserver.observe(...)` → `BehavioralSnapshot`.

It must not write files, call the LLM gateway, or change agent/world state.

### Evaluation

**Evaluation** happens **after** the simulation finishes. It reads artifacts and writes `evaluation.json`.

It does not sit inside the tick loop.

### Replay

**Replay** reconstructs or re-executes a past run from logged artifacts.

Replay is **not** “run the whole experiment again with a live LLM and hope it matches bit-for-bit.”

See [14_REPLAY.md](14_REPLAY.md).

---

## A classroom analogy (and where it stops)

Think of the laboratory like a carefully managed classroom exercise:

| Analogy | Platform |
|---------|----------|
| Classroom schedule | 9-phase engine loop |
| Students | Agents |
| Classroom layout / seats | Environment + topology |
| Student notebooks | Memory engines |
| How students choose what to say/do | Planning / policy modules |
| Teacher’s observation clipboard | Behavior observer |
| Exam grading after class | Evaluation |
| Security camera footage replay | Replay |
| School office that books rooms and files paperwork | Controller / CLI |

Where the analogy **stops**:

- The “teacher” (engine) is **cognition-blind**: it does not grade thinking style during the tick; it only enforces schedule and contracts.
- Randomness is carefully partitioned into named RNG streams so experiments stay comparable.
- Log files have **exclusive writers**. Two modules must never casually write the same file.
- Frozen contracts matter more than “whatever works in my local script.”

---

## What students are expected to build

| Role | Scientific ownership | Typical code location |
|------|----------------------|------------------------|
| Student 1 | Memory architectures | `src/modules/memory/` |
| Student 2 | Planning procedures | `src/modules/planning/` |
| Student 3 | Behavioral measurement / drift | `src/modules/behavior/` |
| Student 4 | Evaluation metrics / matched-seed contrasts | `src/modules/evaluation/` |

Reference implementations already exist (`FifoMemoryEngine`, `MockLLMPolicy`, `DefaultBehaviorObserver`, `macro_eval`, …). You will usually **extend or replace** modules behind the same interfaces.

---

## What you should NOT modify casually

> **DO NOT MODIFY WITHOUT SUPERVISOR / CONTRACT CHANGE**

These are platform / frozen areas:

- `src/core/engine.py` 9-phase order and Option A timeout semantics
- RNG ownership and ledger derivation rules (`src/core/ledger.py`)
- Artifact ownership (who may write which file)
- Schemas / failure taxonomy (`src/core/schemas.py`, `src/core/config.py`)
- Measurement-mode cache behavior in the gateway
- Replay semantics
- Dependency direction (who may import whom)
- Controller becoming a “second engine”

> **SAFE TO MODIFY AS A STUDENT**

- New classes under your module folder that implement the correct Protocol
- Tests for your module
- Experiment YAML that selects your module type (when wiring is extended)
- Documentation notes / analysis notebooks outside frozen contracts

See [17_HOW_TO_ADD_A_NEW_MODULE.md](17_HOW_TO_ADD_A_NEW_MODULE.md) for the full checklist.

---

## Known MVP limitations — do not fix casually

The Phase 1 MVP has **accepted limitations**. They are documented in the freeze / audit materials (especially [`../FINAL_AUDIT.md`](../FINAL_AUDIT.md)). They are **not** invitations for students to redesign the platform.

> **KNOWN MVP LIMITATION — DO NOT “FIX” WITHOUT SUPERVISOR REVIEW**

| Limitation | Plain-language meaning |
|------------|------------------------|
| Option A planning timeout | The engine can give up waiting and fall back to wait, but it **cannot physically kill** an already-running ordinary synchronous Python `propose` call. Late results are discarded; a hung call may keep a concurrency slot busy. |
| `conflict_resolution_rng` | Derived and recorded in manifests, but **intentionally unused**. Occupancy uses shuffle + first-arrival via `environment_rng`. |
| Lockfile provenance fallback | There may be no `poetry.lock` / `uv.lock` / `pdm.lock` in the repo; manifests may hash the documented `pyproject.toml` `[project].dependencies` block instead. |
| Golden dataset circularity risk | Synthetic drift calibration can be circular if misused as “proof” of the same rules that generated it. Treat it as a regression aid, not final science. |
| Import-graph tests | Representative guards, **not** a mathematical proof of every possible dependency edge. |
| Replay vs live LLM | Replay reconstructs / re-applies **logged** execution. It does **not** promise live-provider bit-for-bit reproduction. |
| Level-0 baseline | Deliberately simple (fixed candidates, local scores). Not a validated social-science finding. |
| Green tests ≠ green architecture | Passing pytest does **not** authorize changing any of the semantics above. |

If you think you found a “bug” that is actually one of these rows, open a discussion with your supervisor instead of editing the engine or contracts.

---

## Quick “can I run it?” check

From the repository root (Python **3.10+**):

```bash
pip install -e ".[dev]"
python run_simulation.py
pytest
```

Default smoke profile: **5 agents**, **10 ticks**, seed `[42]`.

This is a development smoke profile, **not** the scientific MVP population (`N ∈ [10, 30]` under `run_profile=experiment`).

Details: [15_CONTROLLER_AND_CLI.md](15_CONTROLLER_AND_CLI.md), [18_HOW_TO_RUN_TESTS_AND_DEBUG.md](18_HOW_TO_RUN_TESTS_AND_DEBUG.md).

---

## Five-stage learning path

Also summarized in [README.md](README.md). Use this as your course map.

### Stage 1 — Learn the Python concepts needed here

| | |
|---|---|
| **Reading** | [01_PYTHON_CONCEPTS_YOU_NEED.md](01_PYTHON_CONCEPTS_YOU_NEED.md) |
| **Difficulty** | Beginner |
| **Learning goals** | Type hints; Pydantic models; `Protocol`; frozen/immutable models; async vs sync; threads / locks / semaphores at a **conceptual** level |

**Ready to continue when…**

- [ ] You can read a function signature with types without panic
- [ ] You know why configs are frozen
- [ ] You know Protocol ≈ “object has these methods”
- [ ] You know sync code runs top-to-bottom; async can pause at `await`

**Self-check**

1. What problem do type hints solve for humans and tools?
2. What does Pydantic do when a field has the wrong type?
3. Why might two unrelated classes both satisfy `MemoryEngine`?
4. What is the difference between “async function” and “running many agents with a thread pool” at a high level?
5. Why is one shared global `random.random()` dangerous in a science lab?

### Stage 2 — Understand architecture and contracts

| | |
|---|---|
| **Reading** | [02_BIG_PICTURE_ARCHITECTURE.md](02_BIG_PICTURE_ARCHITECTURE.md) through [08_SIMULATION_ENGINE.md](08_SIMULATION_ENGINE.md) (prioritize 02, 05, 06, 08) |
| **Difficulty** | Intermediate |
| **Learning goals** | Ports vs implementations; dependency direction; RNG ownership; artifact ownership; nine-phase engine |

**Ready to continue when…**

- [ ] You can sketch Configuration → Controller → Engine → modules → logs → evaluation
- [ ] You know memory/policy must not import environments
- [ ] You know which module writes which artifact
- [ ] You can list the nine phases

**Self-check**

1. What is the difference between a port (`Protocol`) and an implementation (concrete class)?
2. Why is the controller allowed to import concrete modules while the engine is not?
3. Who owns `environment_rng` draws for execution shuffle?
4. May the observer open `behavior.jsonl` and write lines?
5. What happens in phase 3 if planning times out?

### Stage 3 — Trace one simulation end-to-end

| | |
|---|---|
| **Reading** | [16_END_TO_END_EXECUTION_TRACE.md](16_END_TO_END_EXECUTION_TRACE.md) (with links back to earlier chapters) |
| **Difficulty** | Intermediate |
| **Learning goals** | Connect CLI, config, controller, ledger, environment, gateway, engine phases, logging, evaluation, replay |

**Ready to continue when…**

- [ ] You can tell the story of tick 0 for three agents without memorizing file paths blindly
- [ ] You know where randomness and file writes happen

**Self-check**

1. Who creates the engine in a normal `python run_simulation.py` run?
2. Who chooses an action (the *intent*)?
3. Who decides whether a move is legal?
4. Who writes `events.jsonl`, `behavior.jsonl`, `evaluation.json`, and manifests?
5. Does execution replay call `PolicyEngine.propose`?

### Stage 4 — Study your assigned module

| Role | Primary reading | Also useful |
|------|-----------------|-------------|
| Memory | [09_MEMORY_MODULES.md](09_MEMORY_MODULES.md) | [04](04_CONFIG_AND_SCHEMAS.md), [17](17_HOW_TO_ADD_A_NEW_MODULE.md) §A |
| Planning | [10_PLANNING_MODULES.md](10_PLANNING_MODULES.md) | [12](12_GATEWAY_AND_MOCK_LLM.md) if LLM; [17](17_HOW_TO_ADD_A_NEW_MODULE.md) §B |
| Behavior | [11_BEHAVIOR_AND_OBSERVATION.md](11_BEHAVIOR_AND_OBSERVATION.md) | [17](17_HOW_TO_ADD_A_NEW_MODULE.md) §C |
| Evaluation | [13_EVALUATION.md](13_EVALUATION.md) | [14](14_REPLAY.md) as a consumer; [06](06_LOGGING_AND_ARTIFACTS.md) |

| | |
|---|---|
| **Difficulty** | Intermediate |
| **Learning goals** | Your Protocol; allowed dependencies; forbidden dependencies; how tests wire your class without changing contracts |

**Prerequisites:** Stages 1–3 complete.

**Ready to continue when…**

- [ ] You can name every required method on your Protocol
- [ ] You know your “must not import / must not write” list
- [ ] You know how fallback interacts with your role (especially observers)

**Self-check**

1. What is the exact Protocol (or evaluation entrypoint) for your role?
2. Give two forbidden dependencies for your role.
3. Does your module write any run-directory artifact? If yes, which one only?
4. How should fallback ticks affect drift / cooperation metrics?
5. How do you wire a new class in tests without a contract change?

### Stage 5 — Implement one safe exercise

| | |
|---|---|
| **Reading** | [17_HOW_TO_ADD_A_NEW_MODULE.md](17_HOW_TO_ADD_A_NEW_MODULE.md), [18_HOW_TO_RUN_TESTS_AND_DEBUG.md](18_HOW_TO_RUN_TESTS_AND_DEBUG.md) |
| **Difficulty** | Intermediate |
| **Learning goals** | Implement behind a Protocol; test; avoid frozen edits |

**Safe exercises (examples)**

- Tiny deterministic `MemoryEngine` (last-*k* buffer)
- AlwaysWait-style `PolicyEngine` (no LLM)
- Observer that adds one metric field but **never** writes files

These must **not** require changing frozen contracts, schemas, RNG ownership, or artifact writers.

**Ready to submit when…**

- [ ] Chapter 17 checklist passes
- [ ] Relevant pytest tests pass
- [ ] Diff does not touch engine/schemas/ledger/gateway ownership rules
- [ ] You did not import private `_`-prefixed helpers from reference modules as APIs

**Self-check**

1. Is your class usable wherever the Protocol is expected?
2. Did you avoid dual-writing artifacts?
3. Is randomness absent or correctly owned?
4. Did you add tests?
5. Would “making the engine special-case my class” be wrong? (Yes.)

---

## Short chapter order (reference)

1. This file (`00`)
2. Stage 1 → [01](01_PYTHON_CONCEPTS_YOU_NEED.md)
3. Stage 2 → [02](02_BIG_PICTURE_ARCHITECTURE.md)–[08](08_SIMULATION_ENGINE.md)
4. Stage 3 → [16](16_END_TO_END_EXECUTION_TRACE.md)
5. Stage 4 → your module chapter(s)
6. Stage 5 → [17](17_HOW_TO_ADD_A_NEW_MODULE.md)–[18](18_HOW_TO_RUN_TESTS_AND_DEBUG.md)
7. Keep [19_GLOSSARY.md](19_GLOSSARY.md) and [20_FILE_BY_FILE_REFERENCE.md](20_FILE_BY_FILE_REFERENCE.md) nearby

Next: [01_PYTHON_CONCEPTS_YOU_NEED.md](01_PYTHON_CONCEPTS_YOU_NEED.md).
