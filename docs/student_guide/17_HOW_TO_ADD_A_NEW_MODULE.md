# 17 — How to Add a New Module

This is the practical chapter for coursework.

You will learn how to add:

- A. a new `MemoryEngine`
- B. a new `PolicyEngine`
- C. a new `BehaviorObserver`

…without breaking frozen contracts.

> **SAFE TO MODIFY AS A STUDENT**  
> New classes under your module directory that implement the correct Protocol, plus tests.

> **DO NOT MODIFY WITHOUT SUPERVISOR / CONTRACT CHANGE**  
> Protocol method signatures, schemas/enums, engine phases, RNG ownership, artifact writers, dependency direction, measurement cache rules, replay semantics. Adding a new `memory_type` / `policy_type` string to `ExperimentConfig` is a **contract** change — ask before expanding those Literals and controller factories.

Passing pytest is necessary. It is **not** automatic permission to change architecture.

---

## Shared rules for every student module

1. Depend on **L0 contracts** (`core.schemas`, Protocols). Prefer not to import the engine.
2. Do not import forbidden packages for your role (tables below).
3. Prefer deterministic algorithms. If you need randomness, you need an **explicit** owned stream — usually you do **not**.
4. Do not write run artifacts from inside memory/policy/observer.
5. Keep methods sync where the Protocol is sync (`propose`, `retrieve`, `store`, `observe`).
6. Return real schema objects, not raw dicts.

Import-boundary tests will fail many forbidden imports automatically (`tests/test_import_graph.py`, `tests/test_modules.py`).

---

## A. Creating a new MemoryEngine

### Protocol

`MemoryEngine` in `src/core/protocols.py`:

```python
def retrieve(self, agent_id: str, perception: Perception, tick: int) -> MemoryContext: ...
def store(self, record: ExperienceRecord) -> None: ...
```

### Minimum required methods

Exactly those two.

### Allowed dependencies

- `core.schemas` (`Perception`, `ExperienceRecord`, `MemoryContext`, …)
- Python stdlib (`collections`, `hashlib`, `math`, …)

### Forbidden dependencies

- `environments*`
- `core.gateway` / providers
- `core.engine`
- observer / evaluation / replay
- writing `events.jsonl` / `behavior.jsonl`

### Skeleton

```python
# src/modules/memory/my_memory.py
from __future__ import annotations

from core.schemas import ExperienceRecord, MemoryContext, Perception


class MyMemoryEngine:
    """Example Student 1 module — rename and implement for real research."""

    def __init__(self, *, capacity: int = 16) -> None:
        if capacity < 1:
            raise ValueError("capacity must be >= 1")
        self._capacity = capacity
        self._by_agent: dict[str, list[ExperienceRecord]] = {}

    def retrieve(
        self,
        agent_id: str,
        perception: Perception,
        tick: int,
    ) -> MemoryContext:
        # Teaching simplification: ignore perception content; real modules may use it.
        records = list(self._by_agent.get(agent_id, []))
        return MemoryContext(
            agent_id=agent_id,
            tick=tick,
            retrieved_records=records,
            summary=None,
        )

    def store(self, record: ExperienceRecord) -> None:
        bucket = self._by_agent.setdefault(record.agent_id, [])
        bucket.append(record)
        overflow = len(bucket) - self._capacity
        if overflow > 0:
            del bucket[0:overflow]
```

Optional: mark intent with `typing.runtime_checkable` checks in tests:

```python
from core.protocols import MemoryEngine

assert isinstance(MyMemoryEngine(), MemoryEngine)
```

### How to test

Add tests in `tests/` (new file or extend `test_modules.py`):

- retrieve empty before store
- store then retrieve returns expected records
- capacity / eviction behavior
- per-agent isolation
- AST/import check: module source must not import gateway/environments
- optionally drive one `SimulationEngine` tick with doubles + your memory (see `test_engine_runs_with_production_student_modules`)

### How to wire for an experiment

Today the controller factory `_build_memory` only knows:

`null` | `fifo` | `vector`

Options without a contract change:

1. **Tests / notebooks:** construct `SimulationEngine(..., memory=MyMemoryEngine(), ...)` directly (supported; engine is independently usable).
2. **With supervisor:** extend `MemoryType` Literal + `_build_memory` + experiment YAML.

### Frozen contracts that must remain unchanged

- `retrieve` / `store` signatures
- `MemoryContext` / `ExperienceRecord` shapes
- memory must not become ground-truth world state
- no artifact writes from memory

---

## B. Creating a new PolicyEngine

### Protocol

```python
def propose(
    self,
    agent_id: str,
    perception: Perception,
    memory: MemoryContext,
    tick: int,
) -> ActionProposal: ...
```

### Allowed dependencies

- `core.schemas` action types
- optional injected gateway port (`complete` only) for LLM policies
- stdlib

### Forbidden dependencies

- `environments*`
- mutating `AgentState`
- observer / evaluation / engine internals
- writing files
- owning a private scientific RNG stream for MockLLM-like randomness (use gateway / ledger stream)

### Skeleton (LLM-free)

```python
# src/modules/planning/my_policy.py
from __future__ import annotations

from core.schemas import ActionProposal, MemoryContext, Perception, WaitAction


class AlwaysWaitPolicy:
    def propose(
        self,
        agent_id: str,
        perception: Perception,
        memory: MemoryContext,
        tick: int,
    ) -> ActionProposal:
        del perception, memory, tick
        return WaitAction(agent_id=agent_id)
```

### Skeleton (LLM-mediated)

The **stable architectural dependency** is a narrow injected gateway interface
(`complete(LLMRequest) -> LLMResponse`), not a private helper inside
`MockLLMPolicy`.

In Python, names that start with `_` (like `_run_async` inside
`mock_policy.py`) are normally **private implementation details**. They are
**not** a platform contract. Do **not** import `_run_async` into your module
and treat it as a supported API — it could change without notice.

`PolicyEngine.propose` is **synchronous**, while `gateway.complete` is
**async**. `MockLLMPolicy` bridges that gap with a private helper. For your
own policy you may either:

1. **Prefer:** study `MockLLMPolicy` and model your class after it (copy the
   *idea*, not a private import), or
2. Place a small local sync→async helper **inside your tutorial module**,
   clearly understood as a teaching pattern — **not** a new platform contract.

```python
# src/modules/planning/my_policy.py
# Teaching example — not a new platform contract.
from __future__ import annotations

import asyncio
import concurrent.futures
from typing import Protocol, runtime_checkable

from core.schemas import (
    ActionProposal,
    LLMRequest,
    LLMResponse,
    MemoryContext,
    Perception,
    WaitAction,
)


@runtime_checkable
class LLMGatewayPort(Protocol):
    """Narrow injected door — this is the stable dependency."""

    async def complete(self, request: LLMRequest) -> LLMResponse: ...


def _await_gateway(coro: object) -> LLMResponse:
    """Local sync→async bridge for this example only.

    Teaching pattern (inspired by MockLLMPolicy). Not a platform API.
    Names with a leading underscore are private to *this* file.
    """

    async def _await_response() -> LLMResponse:
        result = await coro  # type: ignore[misc]
        if not isinstance(result, LLMResponse):
            raise TypeError("gateway.complete must return LLMResponse")
        return result

    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(_await_response())

    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(asyncio.run, _await_response()).result()


class MyLlmPolicy:
    def __init__(
        self,
        gateway: LLMGatewayPort,
        *,
        run_id: str,
        model_id: str,
        prompt_version: str,
    ) -> None:
        self._gateway = gateway
        self._run_id = run_id
        self._model_id = model_id
        self._prompt_version = prompt_version

    def propose(
        self,
        agent_id: str,
        perception: Perception,
        memory: MemoryContext,
        tick: int,
    ) -> ActionProposal:
        prompt = (
            f"agent={agent_id} tick={tick} "
            f"memory_n={len(memory.retrieved_records)}"
        )
        request = LLMRequest(
            model_id=self._model_id,
            prompt=prompt,
            prompt_version=self._prompt_version,
            run_id=self._run_id,
            tick=tick,
            agent_id=agent_id,
        )
        response = _await_gateway(self._gateway.complete(request))
        # Parse response.text into Move/Speak/Wait — never invent new action_type strings.
        del perception, response
        return WaitAction(agent_id=agent_id)
```

Do **not** write `from modules.planning.mock_policy import _run_async`.

### Testing tips

- Protocol check `isinstance(policy, PolicyEngine)`
- Determinism: same inputs → same proposal (especially important for baselines)
- Level-0 style policies: assert no gateway import via AST
- Engine timeout tests already prove fallback works even if your policy stalls — do not change engine to “fix” a slow policy

### Wiring

Controller understands `mock_llm` and `level0_baseline` only unless contracts are extended.

Until then, inject your policy in tests when constructing `SimulationEngine`.

---

## C. Creating a new BehaviorObserver

### Protocol

```python
def observe(
    self,
    run_id: str,
    perception: Perception,
    proposed_action: ActionProposal,
    action_result: ActionResult,
) -> BehavioralSnapshot: ...
```

### Allowed dependencies

- `core.schemas` only (practically)

### Forbidden dependencies

- file I/O (`open`, `Path.write_*`, jsonl writers)
- gateway
- environment / engine mutation
- “fixing” the world when something looks wrong

### Skeleton

```python
# src/modules/behavior/my_observer.py
from __future__ import annotations

from core.schemas import (
    ActionProposal,
    ActionResult,
    BehavioralSnapshot,
    Perception,
)


class MyBehaviorObserver:
    def observe(
        self,
        run_id: str,
        perception: Perception,
        proposed_action: ActionProposal,
        action_result: ActionResult,
    ) -> BehavioralSnapshot:
        included = action_result.action_origin != "fallback"
        executed = action_result.executed_action
        return BehavioralSnapshot(
            run_id=run_id,
            tick=perception.tick,
            agent_id=perception.agent_id,
            action_origin=action_result.action_origin,
            included_in_drift_calculation=included,
            proposed_action_type=proposed_action.action_type,
            success=action_result.success,
            executed_action_type=None if executed is None else executed.action_type,
            failure_reason=action_result.failure_reason,
            metrics={
                "used_fallback": 0.0 if included else 1.0,
                # Add research metrics carefully; keep fallback exclusion honest.
            },
        )
```

**Critical invariant:** if `action_origin == "fallback"`, `included_in_drift_calculation` must be `False` (schema enforces this relationship).

The engine writes `behavior.jsonl`. Your observer only returns objects.

### Testing

- fallback excluded from drift
- no file I/O / gateway symbols in AST
- constructor must not accept a sneaky `gateway=` parameter (existing tests reject that pattern on the default observer)

---

## Student development checklist

Before submitting a module, check:

| Check | Question |
|-------|----------|
| Deterministic? | Same inputs → same outputs (or randomness only via approved streams)? |
| Correct Protocol? | Exact method names/signatures? |
| No forbidden imports? | Run relevant import-boundary tests |
| No artifact ownership violations? | Observer/memory/policy do not write run files? |
| Correct RNG ownership? | No private global `random` for science identity? |
| No environment-specific branching in engine? | You did not edit engine to special-case your module? |
| Fallback behavior correct? | You did not try to bypass engine fallback? Observer excludes fallbacks? |
| Tests included? | Unit + at least one engine-wiring test if feasible |
| mypy mindset? | Types match schemas; no `Any` smuggling on internal flow |
| Contracts unchanged? | No silent schema/enum/phase edits “to make it easier” |

---

## What “tests pass” does not mean

Tests can pass while you still violate science rules if:

- you dual-write artifacts in a way tests do not cover
- you consume the wrong RNG stream
- you treat environment rejection as “policy drift”
- you change measurement caching
- you edit frozen docs/code without supervisor approval

When unsure, open `docs/FREEZE_MATRIX.md` and ask.

Next: [18_HOW_TO_RUN_TESTS_AND_DEBUG.md](18_HOW_TO_RUN_TESTS_AND_DEBUG.md).
