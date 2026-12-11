# 01 — Python Concepts You Need

This chapter teaches the advanced Python ideas used in this repository.

For each idea you will see:

1. a beginner explanation
2. a tiny standalone example
3. why this project uses it
4. where it appears in the repo

You do **not** need to memorize every detail before continuing. Use this as a reference while reading later chapters.

---

## 1. Type hints

**Idea:** A type hint is an annotation that says “this variable / parameter / return value is meant to be this kind of thing.”

Python still runs without them. They help humans and tools (like **mypy**) catch mistakes early.

```python
def greet(name: str) -> str:
    return "hello " + name
```

**Why this project uses them:** Contracts are strict. A perception is not a dict; an action proposal is not a bare string.

**Where:** Almost every `.py` file under `src/`. Example: `PolicyEngine.propose(...) -> ActionProposal` in `src/core/protocols.py`.

---

## 2. `Optional`, unions, and generics (simple view)

**Union** means “this value can be one of several types.”

In modern Python 3.10+ you write `A | B`:

```python
def maybe_name(value: str | None) -> str:
    if value is None:
        return "unknown"
    return value
```

Older style used `Optional[str]` (same meaning as `str | None`).

**Generics (simple view):** a container of a type, e.g. `list[str]`, `dict[str, int]`.

```python
scores: dict[str, float] = {"a": 1.0}
```

**Why here:** Many fields are optional on purpose (`failure_reason: FailureReason | None`), and collections are typed (`dict[str, Perception]`).

**Where:** `src/core/schemas.py`, `src/core/engine.py`.

---

## 3. Tuples vs lists

| | List | Tuple |
|---|------|-------|
| Mutable? | Yes | Usually treated as fixed |
| Syntax | `[1, 2]` | `(1, 2)` |
| Typical meaning | growing collection | fixed record / coordinates |

```python
position = (2, 0)          # tuple: graph node encoding often uses (node_id, 0)
neighbors = ["a", "b"]     # list: can grow/shrink
```

**Why here:** `Position` is `tuple[int, int]`. Seeds in config become `tuple[int, ...]` after validation. Immutability helps frozen configs.

**Where:** `Position` in `schemas.py`; `run_seeds` in `ExperimentConfig`.

---

## 4. Enums

An **enum** is a closed set of named constants.

```python
from enum import Enum

class Color(str, Enum):
    RED = "RED"
    BLUE = "BLUE"

c = Color.RED
print(c.value)  # "RED"
```

**Why here:** Failures must use a closed vocabulary so drift analysis and logs stay comparable.

**Where:** `FailureReason` in `src/core/schemas.py` with exactly seven values:

`LLM_TIMEOUT`, `SCHEMA_ERROR`, `RATE_LIMIT`, `PROVIDER_ERROR`, `INVALID_ACTION`, `ENVIRONMENT_REJECTION`, `EXECUTION_CONFLICT`.

Related idea: `Literal["move", "speak", "wait"]` is a closed set of string values without a full Enum class.

---

## 5. Dataclasses

A **dataclass** is a convenient way to make a simple class that mainly holds data.

```python
from dataclasses import dataclass

@dataclass(frozen=True)
class Point:
    x: int
    y: int

p = Point(1, 2)
# p.x = 9  # would fail if frozen=True
```

**Why here:** Some internal helpers use dataclasses (lighter than Pydantic). Example: `_VectorEntry` in memory, `ExecutionReplayTick` in the engine.

**Where:** `src/modules/memory/mock_memory.py`, `src/core/engine.py`.

---

## 6. Pydantic `BaseModel`

**Pydantic** is a library that builds data models with automatic validation and (de)serialization.

```python
from pydantic import BaseModel, ConfigDict

class Person(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    name: str
    age: int

Person(name="Ada", age=36)          # OK
# Person(name="Ada", age="nope")    # ValidationError
# Person(name="Ada", age=1, extra=1)  # forbidden extra field
```

**Why here:** All scientific/runtime contracts must reject malformed data early. Raw `dict[str, Any]` is prohibited on internal data flow.

**Where:** `src/core/schemas.py`, `src/core/config.py`.

---

## 7. Validation

**Validation** means checking that data obeys rules before the rest of the program trusts it.

```python
from pydantic import field_validator

class Speak(BaseModel):
    content: str

    @field_validator("content")
    @classmethod
    def nonempty(cls, value: str) -> str:
        if value == "":
            raise ValueError("content must be non-empty")
        return value
```

**Why here:** Speak actions cannot have empty content; agent ids cannot contain `:`; topology probabilities must be in `[0, 1]`.

**Where:** `@field_validator` / `@model_validator` throughout schemas and config.

---

## 8. Frozen / immutable models

**Frozen** means “after construction, fields must not change.”

```python
cfg = Person(name="Ada", age=36)
# cfg.age = 37  # error when frozen=True
```

**Why here:** Configs and contract objects must not silently mutate mid-run. That would destroy scientific provenance.

**Where:** Almost all Pydantic models use `frozen=True` and `extra="forbid"`.

To “update” a frozen model, code uses `model_copy(update={...})` (for example ethics approval), creating a new object rather than mutating the old one.

---

## 9. Decorators

A **decorator** is syntax sugar for wrapping a function/class.

```python
def loudly(fn):
    def wrapper(*args, **kwargs):
        print("calling", fn.__name__)
        return fn(*args, **kwargs)
    return wrapper

@loudly
def add(a, b):
    return a + b

add(1, 2)  # prints then returns 3
```

**Why here:** Pydantic validators, `runtime_checkable` Protocols, and dataclass markers are decorator-based.

**Where:** `@runtime_checkable` on Protocols; `@field_validator` on models.

---

## 10. `Protocol` and structural typing

### Interface idea

Sometimes you care about **what methods an object has**, not its exact class name.

If something can `.retrieve(...)` and `.store(...)`, the engine can use it as memory — even if you invent a brand-new class.

### Tiny Protocol example

```python
from typing import Protocol, runtime_checkable

@runtime_checkable
class Greeter(Protocol):
    def greet(self, name: str) -> str: ...

class Friendly:
    def greet(self, name: str) -> str:
        return f"hi {name}"

def shout(g: Greeter) -> str:
    return g.greet("world").upper()

print(shout(Friendly()))  # HI WORLD
print(isinstance(Friendly(), Greeter))  # True when runtime_checkable
```

This is **structural typing**: “if it quacks like a duck…”

**Why here:** The engine depends on Protocols, not concrete student classes. That keeps the kernel cognition-blind and testable with doubles.

**Where:** `src/core/protocols.py`:

- `MemoryEngine`
- `PolicyEngine`
- `BehaviorObserver`
- `TopologyEngine`
- `MetricsEmitter`

`EnvironmentAdapter` lives in `src/environments/base.py` (not in `protocols.py`, by design).

---

## 11. Dependency injection

**Dependency injection** means: instead of a class creating its own helpers internally, the caller **passes them in**.

```python
class Engine:
    def __init__(self, memory, policy):
        self.memory = memory
        self.policy = policy

engine = Engine(memory=FifoMemoryEngine(), policy=Level0BaselinePolicy())
```

**Why here:** Tests can inject fakes. Controllers can wire real modules. The engine never hard-codes `FifoMemoryEngine`.

**Where:** `SimulationEngine.__init__` takes `environment`, `memory`, `policy`, `observer`, `metrics`, `environment_rng`. `ExperimentController` wires them.

---

## 12. Inheritance vs composition

**Inheritance:** “is-a” (`MockEnvironment` is a `GridWorldAdapter`).

**Composition:** “has-a” (engine *has* a memory engine, a policy, an observer).

```python
class Car:
    def __init__(self, engine):
        self.engine = engine  # composition
```

**Why here:** Prefer composition for cognition modules. The laboratory kernel composes Protocols. Inheritance appears for adapter reuse (`MockEnvironment(GridWorldAdapter)`).

---

## 13. Exceptions

Exceptions signal failures that normal return values cannot express cleanly.

```python
class BudgetExceeded(RuntimeError):
    pass

def pay(cost: float, budget: float) -> None:
    if cost > budget:
        raise BudgetExceeded("too expensive")
```

**Why here:** Typed failures (`EthicsAuditRequiredError`, `UnknownStreamError`, `CostBudgetExceededError`, planning errors) keep boundaries clear. The engine maps planning exceptions to `FailureReason` and falls back to wait.

**Where:** `src/core/ethics.py`, `ledger.py`, `gateway.py`, `engine.py` (`classify_planning_failure`).

---

## 14. Context managers

A **context manager** is an object used with `with`, usually to acquire then release a resource.

```python
with open("note.txt", "w", encoding="utf-8") as f:
    f.write("hello")
# file closed automatically
```

**Why here:** Thread pools and temporary executors often use `with ThreadPoolExecutor(...)`. File writes in helpers may use `with`.

**Where:** temporary thread pools (for example inside reference planning when bridging sync→async), various test and I/O paths. Private helpers that start with `_` are implementation details, not platform APIs.

---

## 15. `pathlib.Path`

`Path` is an object-oriented way to work with file paths.

```python
from pathlib import Path

run_dir = Path("runs") / "example"
events = run_dir / "events.jsonl"
print(events.name)  # events.jsonl
```

**Why here:** Run directories, manifests, and YAML loaders use `Path` instead of fragile string concatenation.

**Where:** `controller.py`, `logger.py`, `run_simulation.py`, evaluation/replay modules.

---

## 16. JSON and JSONL

**JSON** is a text format for nested data (`{"a": 1}`).

**JSONL** (JSON Lines) is a file where **each line is one JSON object**.

```text
{"tick": 0, "agent_id": "agent_0"}
{"tick": 0, "agent_id": "agent_1"}
```

**Why here:** Event logs grow one record at a time. JSONL appends safely line by line.

**Where:** `events.jsonl`, `behavior.jsonl` under each run directory.

---

## 17. Async functions, `await`, and event loops

A normal function runs top to bottom.

An **`async def`** function can pause at `await` while waiting for something (I/O, timers, other tasks) without blocking the whole program design.

```python
import asyncio

async def work() -> str:
    await asyncio.sleep(0.01)
    return "done"

print(asyncio.run(work()))
```

The **event loop** schedules async tasks.

**Why here:** Planning concurrency uses asyncio (`Semaphore`, `wait_for`) even though `PolicyEngine.propose` itself is **synchronous**. The engine runs sync `propose` inside a thread pool and awaits completion with a deadline.

Gateway `complete` is async.

**Where:** `SimulationEngine._plan_actions`, `LLMGateway.complete`, `MockLLMProvider.complete`.

---

## 18. Semaphores

A **semaphore** limits how many tasks may enter a section at once.

```python
import asyncio

sem = asyncio.Semaphore(2)  # at most 2 holders

async def job(i: int) -> None:
    async with sem:
        await asyncio.sleep(0.01)
```

**Why here:** `max_concurrency` bounds how many agents may plan simultaneously.

**Where:** `SimulationEngine` planning (`asyncio.Semaphore`).

---

## 19. Threads, `ThreadPoolExecutor`, and Futures

A **thread** is another line of execution inside the same process.

`ThreadPoolExecutor` runs callables in worker threads.

A **Future** is a handle for “a result that may not be ready yet.”

```python
from concurrent.futures import ThreadPoolExecutor

def slow_add(a, b):
    return a + b

with ThreadPoolExecutor(max_workers=2) as pool:
    fut = pool.submit(slow_add, 1, 2)
    print(fut.result())  # 3
```

**Why here:** Sync `propose` cannot be safely killed mid-execution in ordinary Python. The engine submits `propose` to a thread pool, waits with a timeout, and if late, **discards** the result while the physical slot may remain occupied until the worker finishes (Option A).

**Where:** `engine.py` planning concurrency; reference LLM policies may also use a short-lived thread when bridging sync `propose` to async `gateway.complete` (private to that module — not a student import target).

---

## 20. Locks

A **lock** ensures only one thread updates shared state at a time.

```python
import threading

lock = threading.Lock()
counter = 0

def bump() -> None:
    global counter
    with lock:
        counter += 1
```

**Why here:** Logger sequence numbers and gateway cache/cost bookkeeping must stay correct under concurrency.

**Where:** `SimulationLogger` / sequence allocation; `LLMGateway` cache single-flight; `CostGate` CSV rewrite.

---

## 21. Hashing / SHA-256

A **hash** maps data to a fixed-size fingerprint. Same input → same output. Tiny input changes → very different output.

```python
import hashlib

digest = hashlib.sha256(b"42:environment_rng").hexdigest()
print(digest[:16])
```

**Why here:**

- RNG stream seeds are derived with SHA-256 (`ledger.derive_stream_seed`)
- Lockfile / prompt template provenance uses SHA-256
- Mock vector embeddings use deterministic hash floats

**Where:** `src/core/ledger.py`, `controller.py` provenance helpers, `MockVectorMemoryEngine`.

---

## 22. Random number generators and determinism

Computers usually generate **pseudorandom** numbers: a sequence determined by a **seed**.

```python
import random

r = random.Random(42)
print(r.random(), r.random())
```

**Deterministic code:** same inputs → same outputs.

**Nondeterministic code:** wall-clock, real network, unordered threading races, or a shared global RNG consumed in unpredictable order.

**Why here:** Scientific matched-seed contrasts require controlled RNG streams. One global `random.random()` shared across subsystems would make results incomparable.

**Where:** [05_RNG_AND_DETERMINISM.md](05_RNG_AND_DETERMINISM.md), `ledger.py`.

---

## 23. pytest, fixtures, and test doubles

**pytest** finds functions named `test_*` and runs them.

```python
def test_add():
    assert 1 + 1 == 2
```

A **fixture** is reusable setup (often via `@pytest.fixture`). This repo often uses plain helpers (`_sim`, `_build_engine`) and pytest’s built-in `tmp_path`.

A **test double** is a fake stand-in for a real dependency.

**Where:** `tests/doubles.py` (`FakeEnvironment`, `FakePolicy`, …). Production modules are tested against Protocols without requiring the full controller.

---

## 24. mypy

**mypy** is a static type checker. It reads type hints and reports inconsistencies without running the program.

Configured in `pyproject.toml` (`strict = true`, Pydantic plugin).

```bash
mypy
```

(Exact invocation may wrap packages listed under `[tool.mypy]`.)

---

## 25. CI (Continuous Integration)

**CI** means an automated system runs tests when you push or open a pull request.

This repository’s workflow (`.github/workflows/ci.yml`) installs the package and runs pytest on Python **3.10, 3.11, and 3.12**.

If your local Python is older than 3.10, installs/tests can fail due to language/dependency requirements — not because your algorithm is wrong.

---

## Mini map: concept → first place to look

| Concept | First file |
|---------|------------|
| Protocol | `src/core/protocols.py` |
| Pydantic schemas | `src/core/schemas.py` |
| Frozen config | `src/core/config.py` |
| RNG ledger | `src/core/ledger.py` |
| Async planning / threads | `src/core/engine.py` |
| Gateway async + locks | `src/core/gateway.py` |
| JSONL logger | `src/utils/logger.py` |
| Test doubles | `tests/doubles.py` |

Next: [02_BIG_PICTURE_ARCHITECTURE.md](02_BIG_PICTURE_ARCHITECTURE.md).
