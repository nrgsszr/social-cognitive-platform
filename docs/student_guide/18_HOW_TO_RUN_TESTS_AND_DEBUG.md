# 18 — How to Run Tests and Debug

## Environment setup

### Supported Python

- **Required:** Python **3.10+** (`requires-python = ">=3.10"` in `pyproject.toml`)
- **CI matrix:** 3.10, 3.11, 3.12
- Older Python (3.9 and below) can fail on dependency/type syntax even if your algorithm is fine

Check:

```bash
python --version
```

### Install

From the repository root:

```bash
pip install -e ".[dev]"
```

Runtime deps: `pydantic>=2`, `pyyaml`, `structlog`  
Dev deps: `pytest`, `pytest-asyncio`, `ruff`, `mypy`, `types-PyYAML`

`[tool.pytest.ini_options]` sets `pythonpath = ["src"]`, so imports like `from core.engine import ...` work in tests.

---

## Running the smoke simulation

```bash
python run_simulation.py
```

Defaults: **5 agents**, **10 ticks**, seed `[42]`, measurement mode, fifo + mock_llm + complete topology.

More flags: [15_CONTROLLER_AND_CLI.md](15_CONTROLLER_AND_CLI.md).

Artifacts appear under `runs/<utc>_<experiment_id>/`.

---

## Running tests

### All tests

```bash
pytest
```

Quiet (CI-style):

```bash
pytest -q
```

### One file

```bash
pytest tests/test_modules.py
pytest -q tests/test_engine.py
```

### One test

```bash
pytest tests/test_engine.py::test_exact_phase_ordering -v
```

### Keyword filter

```bash
pytest -q tests/test_contracts.py -k "double_run or determinism"
```

### Verbose pytest

```bash
pytest -vv
pytest -vv --tb=long
```

Useful files when debugging roles:

| Role | Start here |
|------|------------|
| Memory / planning / observer | `tests/test_modules.py` |
| Engine / timeouts | `tests/test_engine.py` |
| Schemas / determinism | `tests/test_contracts.py` |
| Gateway / logger / ethics | `tests/test_infrastructure.py` |
| Adapters | `tests/test_environment.py` |
| Evaluation | `tests/test_evaluation.py` |
| Replay | `tests/test_replay.py` |
| Import boundaries | `tests/test_import_graph.py` |
| Controller / CLI | `tests/test_controller.py` |

Test doubles live in `tests/doubles.py`.

---

## mypy

Configured in `pyproject.toml` (`strict = true`, Pydantic plugin, packages `core`, `environments`, `modules`, `utils`).

Typical invocation after install:

```bash
mypy
```

If mypy is not on your PATH, use:

```bash
python -m mypy
```

Fix type errors in your module before treating a change as done.

---

## CI

Workflow: `.github/workflows/ci.yml`

On push / pull_request it:

1. installs `pip install -e ".[dev]"`
2. runs full `pytest -q`
3. also runs focused suites (contracts, engine, scientific regression, double-run filter)

Local green on one Python version is good; CI still checks 3.10–3.12.

---

## Reading assertion failures

Common patterns:

### `AssertionError: assert X == Y`

Your function returned a different value than the test expected. Print both sides; check whether you compared volatile fields (`duration_ms`, timestamps).

### `pydantic.ValidationError`

A schema/config invariant failed. Read the error list: missing fields, extra fields (`extra=forbid`), wrong types, model validators (e.g. fallback `ActionResult` must be wait + planning failure).

Examples:

- empty `SpeakAction.content`
- `agent_id` containing `:`
- policy-origin result carrying `LLM_TIMEOUT`

### `EthicsAuditRequiredError`

Demographics present without approval. Pass `--ethics-approver` / notes or clear demographics in experiment YAML.

### `UnknownStreamError`

You asked the ledger for an unregistered stream name.

### `CostBudgetExceededError` / `ModelNotAllowedError`

Gateway/CostGate rejected the call. Check pinned model id and budget config.

### Import / AST failures in `test_import_graph.py`

Your module imported a forbidden dependency. Remove the import; do not `# noqa` your way around science boundaries.

---

## Async / thread debugging basics

Symptoms:

- tests hang
- flaky timeouts
- `RuntimeError: asyncio.run() cannot be called from a running event loop` (reference policies bridge sync `propose` → async `complete` carefully; a naive `asyncio.run` inside an already-running loop can fail — study `MockLLMPolicy`, do not import its private helpers)

Tips:

1. Reproduce with `-vv` and a single test.
2. For engine planning issues, read Option A semantics in [08_SIMULATION_ENGINE.md](08_SIMULATION_ENGINE.md): timed-out workers are **not** killed; late results discarded.
3. Do not add `time.sleep` in policies unless you are deliberately testing timeout behavior.
4. If you block forever on a `threading.Event` in a custom double, always release it in test cleanup (`IndefiniteBlockPolicy` pattern).

---

## Inspecting run artifacts

After `python run_simulation.py`:

```text
runs/<run_id>/
  events.jsonl
  behavior.jsonl
  evaluation.json
  run_manifest.json
  experiment_manifest.json
  cost_logs.csv          # often present with MockLLM
```

### Peek at JSONL (PowerShell)

```powershell
Get-Content runs\<run_id>\events.jsonl -TotalCount 5
Get-Content runs\<run_id>\behavior.jsonl -TotalCount 5
```

### Peek at evaluation

Open `evaluation.json` in an editor. Check `cooperation_rate`, `drift_magnitude`, `n_fallback_excluded`, `per_agent`.

### Causal joins

Join behavior rows to events using `(run_id, tick, agent_id)`. Event Causal Trace IDs also include `phase` and `sequence_no`.

---

## Comparing two deterministic runs

Scientific equality is **not** raw file equality.

Typically **ignore / normalize**:

- timestamps (`started_at_utc`, `ended_at_utc`, created stamps)
- `git_sha` if it can change
- wall-clock `duration_ms` / latency fields

Typically **keep**:

- proposals, origins, failure reasons
- execution order for same seed
- included/excluded behavior flags
- ordered cost log scientific fields (`cost_per_run` ordering rules)

The suite `test_double_run_mock_llm_determinism_smoke` in `tests/test_contracts.py` shows the project’s normalization approach.

Practical workflow:

1. Run twice with the same YAML / seed.
2. Compare normalized `events.jsonl` / `behavior.jsonl` / `evaluation.json`.
3. If they diverge, ask: did any module use global `random`, wall-clock branching, or unordered sets?

---

## Golden scientific regression

```bash
pytest -q tests/test_scientific_regression.py
```

Uses synthetic trajectories under `data/golden_datasets/`. This checks drift-classification methodology, not live LLM bit-identity.

---

## When you are stuck

1. Re-read the Protocol for your module.
2. Find a similar test in `tests/test_modules.py`.
3. Trace one tick with [16_END_TO_END_EXECUTION_TRACE.md](16_END_TO_END_EXECUTION_TRACE.md).
4. Check freeze docs if you feel tempted to edit the engine “just this once.”

Next: [19_GLOSSARY.md](19_GLOSSARY.md).
