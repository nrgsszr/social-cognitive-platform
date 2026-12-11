"""Phase 3 infrastructure tests — ledger consumers: logger, ethics, gateway."""

from __future__ import annotations

import asyncio
import csv
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from core.config import (
    CostBudgetConfig,
    ExperimentConfig,
    SimulationConfig,
    load_experiment_config,
    load_simulation_config,
)
from core.ethics import (
    EthicsAuditGate,
    EthicsAuditRequiredError,
    check_ethics_audit,
)
from core.gateway import (
    COST_LOG_HEADER,
    CostBudgetExceededError,
    LLMGateway,
    LLMTimeoutError,
    MockLLMProvider,
    ModelNotAllowedError,
    PINNED_MODEL_IDS,
    CostGate,
    exact_match_cache_key,
    verify_pinned_model_id,
)
from core.ledger import derive, derive_stream_seed
from core.schemas import (
    LLMRequest,
    MetricsEmittedLog,
    Perception,
    PerceptionCollectedLog,
)
from utils.logger import (
    SequenceNumberAllocator,
    SimulationLogger,
    format_causal_trace_id,
)

ROOT = Path(__file__).resolve().parents[1]
CONFIGS = ROOT / "configs"


def _experiment(**overrides: object) -> ExperimentConfig:
    base = load_experiment_config(CONFIGS / "default_experiment.yaml")
    if not overrides:
        return base
    data = base.model_dump()
    data.update(overrides)
    return ExperimentConfig.model_validate(data)


def _simulation(**overrides: object) -> SimulationConfig:
    base = load_simulation_config(CONFIGS / "default_simulation.yaml")
    if not overrides:
        return base
    data = base.model_dump()
    data.update(overrides)
    return SimulationConfig.model_validate(data)


def _perception_log(
    *,
    run_id: str = "run1",
    tick: int = 0,
    phase: str = "collect_perceptions",
    agent_id: str | None = "agent_0",
    sequence_no: int = 999,
    causal_trace_id: str = "bogus:trace",
) -> PerceptionCollectedLog:
    return PerceptionCollectedLog(
        causal_trace_id=causal_trace_id,
        run_id=run_id,
        tick=tick,
        phase=phase,  # type: ignore[arg-type]
        sequence_no=sequence_no,
        agent_id=agent_id,
        perception=Perception(
            agent_id=agent_id or "agent_0",
            tick=tick,
            position=(0, 0),
        ),
    )


# ---------------------------------------------------------------------------
# Logger / sequence_no / causal trace
# ---------------------------------------------------------------------------


def test_causal_trace_id_format_and_world_agent_token() -> None:
    assert (
        format_causal_trace_id("runA", 0, "collect_perceptions", "agent_0", 0)
        == "runA:0:collect_perceptions:agent_0:0"
    )
    assert (
        format_causal_trace_id("runA", 1, "step_world", None, 3)
        == "runA:1:step_world:-:3"
    )


def test_sequence_no_per_key_gap_free_and_independent_of_global_count() -> None:
    alloc = SequenceNumberAllocator()
    a0 = [alloc.next("r", 0, "plan_actions", "agent_0") for _ in range(3)]
    a1 = [alloc.next("r", 0, "plan_actions", "agent_1") for _ in range(2)]
    other_phase = alloc.next("r", 0, "validate_actions", "agent_0")
    other_tick = alloc.next("r", 1, "plan_actions", "agent_0")
    assert a0 == [0, 1, 2]
    assert a1 == [0, 1]
    assert other_phase == 0
    assert other_tick == 0
    assert alloc.next("r", 0, "plan_actions", "agent_0") == 3


def test_sequence_no_stable_under_concurrent_allocation() -> None:
    alloc = SequenceNumberAllocator()
    n_threads = 8
    per_thread = 50

    def worker() -> list[int]:
        return [
            alloc.next("run", 0, "plan_actions", "agent_0") for _ in range(per_thread)
        ]

    with ThreadPoolExecutor(max_workers=n_threads) as pool:
        results = list(pool.map(lambda _: worker(), range(n_threads)))
    flat = sorted(value for batch in results for value in batch)
    assert flat == list(range(n_threads * per_thread))


def test_simulation_logger_writes_events_jsonl_with_trace_fields(
    tmp_path: Path,
) -> None:
    logger = SimulationLogger(tmp_path)
    fields = logger.event_context_template(
        "run1", 0, "collect_perceptions", "agent_0"
    )
    assert "sequence_no" not in fields
    persisted = logger.log_engine_record(_perception_log(sequence_no=999))
    assert persisted.sequence_no == 0
    assert persisted.causal_trace_id == "run1:0:collect_perceptions:agent_0:0"
    lines = logger.events_path.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 1
    payload = json.loads(lines[0])
    assert payload["sequence_no"] == 0
    assert payload["causal_trace_id"] == "run1:0:collect_perceptions:agent_0:0"


def test_logger_overwrites_caller_supplied_sequence_and_trace(tmp_path: Path) -> None:
    logger = SimulationLogger(tmp_path)
    first = logger.log_engine_record(
        _perception_log(sequence_no=42, causal_trace_id="attacker:0:x:y:99")
    )
    second = logger.log_engine_record(
        _perception_log(sequence_no=0, causal_trace_id="attacker:0:x:y:0")
    )
    assert first.sequence_no == 0
    assert second.sequence_no == 1
    assert first.causal_trace_id.endswith(":0")
    assert second.causal_trace_id.endswith(":1")
    lines = [
        json.loads(line)
        for line in logger.events_path.read_text(encoding="utf-8").splitlines()
    ]
    # Persisted order, no sorting.
    assert [row["sequence_no"] for row in lines] == [0, 1]
    assert lines[0]["causal_trace_id"] == "run1:0:collect_perceptions:agent_0:0"
    assert lines[1]["causal_trace_id"] == "run1:0:collect_perceptions:agent_0:1"


def test_persisted_sequence_no_gap_free_under_concurrent_writes(tmp_path: Path) -> None:
    logger = SimulationLogger(tmp_path)
    n_threads = 8
    per_thread = 25

    def worker(_: int) -> None:
        for _i in range(per_thread):
            logger.log_engine_record(
                _perception_log(
                    run_id="run",
                    tick=0,
                    phase="plan_actions",
                    agent_id="agent_0",
                    sequence_no=12345,
                )
            )

    with ThreadPoolExecutor(max_workers=n_threads) as pool:
        list(pool.map(worker, range(n_threads)))

    lines = [
        json.loads(line)
        for line in logger.events_path.read_text(encoding="utf-8").splitlines()
    ]
    assert len(lines) == n_threads * per_thread
    # Inspect file order directly — do not sort before asserting.
    seqs = [row["sequence_no"] for row in lines]
    assert seqs == list(range(n_threads * per_thread))
    for idx, row in enumerate(lines):
        assert row["causal_trace_id"] == f"run:0:plan_actions:agent_0:{idx}"


def test_persisted_sequence_independent_keys_under_concurrency(tmp_path: Path) -> None:
    logger = SimulationLogger(tmp_path)
    agents = [f"agent_{i}" for i in range(4)]
    per_agent = 20

    def worker(agent_id: str) -> None:
        for _ in range(per_agent):
            logger.log_engine_record(
                _perception_log(
                    run_id="run",
                    tick=0,
                    phase="plan_actions",
                    agent_id=agent_id,
                    sequence_no=999,
                )
            )

    with ThreadPoolExecutor(max_workers=len(agents)) as pool:
        list(pool.map(worker, agents))

    lines = [
        json.loads(line)
        for line in logger.events_path.read_text(encoding="utf-8").splitlines()
    ]
    # Per-key appearance order in the file must be gap-free (no sorting).
    seen: dict[str, list[int]] = {a: [] for a in agents}
    for row in lines:
        seen[row["agent_id"]].append(row["sequence_no"])
    for agent_id, seqs in seen.items():
        assert seqs == list(range(per_agent)), agent_id


# ---------------------------------------------------------------------------
# Ethics
# ---------------------------------------------------------------------------


def test_ethics_rejects_nonempty_demographics_without_approval() -> None:
    cfg = _experiment(demographic_persona_attributes=["age_band"])
    assert cfg.ethics_audit_approved is False
    with pytest.raises(EthicsAuditRequiredError):
        check_ethics_audit(cfg)
    with pytest.raises(EthicsAuditRequiredError):
        EthicsAuditGate(cfg).check()


def test_ethics_allows_empty_demographics_without_approval() -> None:
    cfg = _experiment(demographic_persona_attributes=[])
    check_ethics_audit(cfg)


def test_ethics_record_audit_approval_writes_artifact_and_updates_state(
    tmp_path: Path,
) -> None:
    cfg = _experiment(demographic_persona_attributes=["age_band"])
    gate = EthicsAuditGate(cfg, artifact_dir=tmp_path)
    with pytest.raises(EthicsAuditRequiredError):
        gate.check()
    gate.record_audit_approval(
        experiment_id=cfg.experiment_id,
        approver="supervisor",
        notes="procedural sign-off only",
    )
    gate.check()
    assert gate.experiment_config.ethics_audit_approved is True
    assert gate.experiment_config.ethics_audit_reference is not None
    assert gate.experiment_config.ethics_audit_reference.startswith(
        f"ethics:{cfg.experiment_id}:"
    )
    path = tmp_path / "ethics_audit.json"
    assert path.is_file()
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["approver"] == "supervisor"
    assert data["demographic_persona_attributes"] == ["age_band"]
    assert data["ethics_audit_reference"] == gate.experiment_config.ethics_audit_reference


def test_ethics_module_documents_procedural_safeguard() -> None:
    source = (ROOT / "src" / "core" / "ethics.py").read_text(encoding="utf-8")
    assert "not an automated bias detector" in source.lower()
    assert "procedural" in source.lower()


# ---------------------------------------------------------------------------
# Gateway / MockLLM / cost
# ---------------------------------------------------------------------------


def test_model_pin_checking_rejects_unknown_alias_deprecated() -> None:
    assert verify_pinned_model_id("mock-llm-v1") == "mock-llm-v1"
    assert PINNED_MODEL_IDS == ("mock-llm-v1",)
    with pytest.raises(ModelNotAllowedError):
        verify_pinned_model_id("gpt-4o-mini")
    with pytest.raises(ModelNotAllowedError):
        verify_pinned_model_id("mock-llm")
    with pytest.raises(ModelNotAllowedError):
        verify_pinned_model_id("")
    with pytest.raises(ModelNotAllowedError):
        LLMGateway.from_configs(
            _experiment(model_id="mock-llm-latest"),
            _simulation(),
            run_seed=42,
        )


def test_from_configs_requires_explicit_run_seed() -> None:
    with pytest.raises(ValueError, match="explicit run_seed"):
        LLMGateway.from_configs(_experiment(), _simulation())


def test_mock_llm_deterministic_for_same_stream() -> None:
    seed = derive_stream_seed(42, "mock_llm_rng")
    provider_a = MockLLMProvider(seed)
    provider_b = MockLLMProvider(derive_stream_seed(42, "mock_llm_rng"))
    req = LLMRequest(
        model_id="mock-llm-v1",
        prompt="hello agents",
        prompt_version="v1",
        run_id="r",
        tick=0,
        agent_id="agent_0",
    )

    async def _run() -> tuple[str, str]:
        ra = await provider_a.complete(req)
        rb = await provider_b.complete(req)
        return ra.text, rb.text

    text_a, text_b = asyncio.run(_run())
    assert text_a == text_b


@pytest.mark.asyncio
async def test_mock_llm_order_independent_under_permutation_and_concurrency() -> None:
    requests = [
        LLMRequest(
            model_id="mock-llm-v1",
            prompt=f"prompt-{i}",
            prompt_version="v1",
            run_id="r",
            tick=i % 3,
            agent_id=f"agent_{i}",
        )
        for i in range(12)
    ]

    async def run_order(order: list[int], seed: int) -> dict[str, str]:
        provider = MockLLMProvider(derive_stream_seed(seed, "mock_llm_rng"))
        out: dict[str, str] = {}
        for idx in order:
            req = requests[idx]
            resp = await provider.complete(req)
            out[req.agent_id] = resp.text
        return out

    async def run_concurrent(seed: int) -> dict[str, str]:
        provider = MockLLMProvider(derive_stream_seed(seed, "mock_llm_rng"))

        async def one(req: LLMRequest) -> tuple[str, str]:
            resp = await provider.complete(req)
            return req.agent_id, resp.text

        pairs = await asyncio.gather(*[one(req) for req in requests])
        return dict(pairs)

    seed = 42
    sequential = await run_order(list(range(len(requests))), seed)
    reversed_order = await run_order(list(reversed(range(len(requests)))), seed)
    shuffled = await run_order([0, 11, 2, 9, 4, 7, 6, 5, 8, 3, 10, 1], seed)
    concurrent_a = await run_concurrent(seed)
    concurrent_b = await run_concurrent(seed)

    assert sequential == reversed_order == shuffled == concurrent_a == concurrent_b
    # Distinct agents must not all collapse to one string.
    assert len(set(sequential.values())) > 1


@pytest.mark.asyncio
async def test_measurement_mode_never_cache_hits(tmp_path: Path) -> None:
    gw = LLMGateway.from_configs(
        _experiment(),
        _simulation(execution_mode="measurement"),
        run_dir=tmp_path,
        run_seed=42,
    )
    assert gw.cache_enabled is False
    req = LLMRequest(
        model_id="mock-llm-v1",
        prompt="same prompt",
        prompt_version="v1",
        run_id="r",
        tick=0,
        agent_id="agent_0",
    )
    first = await gw.complete(req)
    second = await gw.complete(req)
    assert first.cache_hit is False
    assert second.cache_hit is False
    # Deterministic MockLLM: identical requests yield identical text even without cache.
    assert first.text == second.text
    other = await gw.complete(
        req.model_copy(update={"agent_id": "agent_1", "prompt": "other"})
    )
    assert other.cache_hit is False
    assert other.text != first.text


@pytest.mark.asyncio
async def test_exploration_exact_match_cache_hit(tmp_path: Path) -> None:
    gw = LLMGateway.from_configs(
        _experiment(),
        _simulation(execution_mode="exploration"),
        run_dir=tmp_path,
        run_seed=99,
    )
    assert gw.cache_enabled is True
    req = LLMRequest(
        model_id="mock-llm-v1",
        prompt="cached",
        prompt_version="v1",
        run_id="r",
        tick=0,
        agent_id="agent_0",
    )
    first = await gw.complete(req)
    second = await gw.complete(req)
    assert first.cache_hit is False
    assert second.cache_hit is True
    assert second.text == first.text
    key = exact_match_cache_key("mock-llm-v1", "cached", "v1")
    assert len(key) == 64


@pytest.mark.asyncio
async def test_exploration_cache_single_flight_one_provider_call(tmp_path: Path) -> None:
    calls = {"n": 0}

    class CountingProvider:
        async def complete(self, request: LLMRequest):
            calls["n"] += 1
            await asyncio.sleep(0.05)
            return await MockLLMProvider(derive_stream_seed(7, "mock_llm_rng")).complete(
                request
            )

    gw = LLMGateway(
        model_id="mock-llm-v1",
        prompt_version="v1",
        execution_mode="exploration",
        cost_budget=CostBudgetConfig(max_auto_spend_usd=10.0),
        timeout_seconds=5.0,
        provider=CountingProvider(),
        run_dir=tmp_path,
    )
    req = LLMRequest(
        model_id="mock-llm-v1",
        prompt="same-key",
        prompt_version="v1",
        run_id="r",
        tick=0,
        agent_id="agent_0",
    )
    results = await asyncio.gather(*[gw.complete(req) for _ in range(8)])
    assert calls["n"] == 1
    texts = {r.text for r in results}
    assert len(texts) == 1
    assert sum(1 for r in results if r.cache_hit) == 7
    assert sum(1 for r in results if not r.cache_hit) == 1


@pytest.mark.asyncio
async def test_exploration_cache_leader_independent_for_shared_prompt(
    tmp_path: Path,
) -> None:
    """Same exact-cache identity must not depend on which agent/tick leads."""
    shared_prompt = "shared-planning-prompt"
    prompt_version = "v1"
    model_id = "mock-llm-v1"
    seed = 42

    # Distinct agents/ticks, identical cache-key fields.
    requests = [
        LLMRequest(
            model_id=model_id,
            prompt=shared_prompt,
            prompt_version=prompt_version,
            run_id="r",
            tick=tick,
            agent_id=agent_id,
        )
        for agent_id, tick in [
            ("agent_0", 0),
            ("agent_1", 0),
            ("agent_2", 1),
            ("agent_3", 2),
            ("agent_0", 1),
            ("agent_1", 2),
        ]
    ]

    async def run_with_order(order: list[int]) -> tuple[list[str], int]:
        calls = {"n": 0}

        class CountingMock:
            def __init__(self) -> None:
                self._inner = MockLLMProvider(derive_stream_seed(seed, "mock_llm_rng"))

            async def complete(self, request: LLMRequest):
                calls["n"] += 1
                await asyncio.sleep(0.01)
                return await self._inner.complete(request)

        gw = LLMGateway(
            model_id=model_id,
            prompt_version=prompt_version,
            execution_mode="exploration",
            cost_budget=CostBudgetConfig(max_auto_spend_usd=10.0),
            timeout_seconds=5.0,
            provider=CountingMock(),
            run_dir=tmp_path / f"order-{'-'.join(map(str, order))}",
        )
        # Stagger starts so different agents can become the single-flight leader.
        async def one(idx: int, delay: float) -> str:
            await asyncio.sleep(delay)
            resp = await gw.complete(requests[idx])
            return resp.text

        delays = [0.0 + 0.002 * pos for pos in range(len(order))]
        texts = await asyncio.gather(
            *[one(idx, delays[pos]) for pos, idx in enumerate(order)]
        )
        # Follow-up hit for the same exact-cache identity.
        follow = await gw.complete(requests[order[0]])
        assert follow.cache_hit is True
        assert follow.text == texts[0]
        return list(texts), calls["n"]

    orders = [
        list(range(len(requests))),
        list(reversed(range(len(requests)))),
        [3, 0, 5, 1, 4, 2],
        [5, 4, 3, 2, 1, 0],
    ]
    baseline_texts, baseline_calls = await run_with_order(orders[0])
    assert baseline_calls == 1
    assert len(set(baseline_texts)) == 1

    for order in orders[1:]:
        texts, calls = await run_with_order(order)
        assert calls == 1
        assert texts == baseline_texts
        assert len(set(texts)) == 1

    # Direct MockLLM (no cache): same cache-key fields ⇒ same text across agents/ticks.
    provider = MockLLMProvider(derive_stream_seed(seed, "mock_llm_rng"))
    direct = [await provider.complete(req) for req in requests]
    assert {r.text for r in direct} == {baseline_texts[0]}

    # Measurement: no cache; still identical text; all cache_hit=False; N provider calls.
    meas_calls = {"n": 0}

    class CountingMeas:
        def __init__(self) -> None:
            self._inner = MockLLMProvider(derive_stream_seed(seed, "mock_llm_rng"))

        async def complete(self, request: LLMRequest):
            meas_calls["n"] += 1
            return await self._inner.complete(request)

    meas = LLMGateway(
        model_id=model_id,
        prompt_version=prompt_version,
        execution_mode="measurement",
        cost_budget=CostBudgetConfig(max_auto_spend_usd=10.0),
        timeout_seconds=5.0,
        provider=CountingMeas(),
        run_dir=tmp_path / "measurement",
    )
    meas_results = await asyncio.gather(*[meas.complete(req) for req in requests])
    assert meas_calls["n"] == len(requests)
    assert all(r.cache_hit is False for r in meas_results)
    assert {r.text for r in meas_results} == {baseline_texts[0]}

    # Same-seed reproducibility across a fresh gateway.
    again = LLMGateway.from_configs(
        _experiment(),
        _simulation(execution_mode="exploration"),
        run_dir=tmp_path / "again",
        run_seed=seed,
    )
    again_resp = await again.complete(requests[0])
    assert again_resp.text == baseline_texts[0]


def test_cost_gate_dry_run_returns_float_and_csv_ownership(tmp_path: Path) -> None:
    gate = CostGate(CostBudgetConfig(), run_dir=tmp_path, model_id="mock-llm-v1")
    estimate = gate.estimate_dry_run(n_agents=5, n_ticks=10)
    assert isinstance(estimate, float)
    assert estimate == 0.0
    row = gate.record_observation(
        run_id="r",
        tick=0,
        agent_id="agent_0",
        model_id="mock-llm-v1",
        prompt_version="v1",
        input_tokens=10,
        output_tokens=5,
        latency_ms=1.0,
        cache_hit=False,
    )
    assert row.cost_usd == 0.0
    assert row.cost_per_run == 0.0
    assert row.cost_per_agent_tick == 0.0
    assert row.observation_unit == "agent_tick"
    path = tmp_path / "cost_logs.csv"
    assert path.is_file()
    with path.open(encoding="utf-8", newline="") as handle:
        reader = csv.reader(handle)
        header = next(reader)
        data_row = next(reader)
    assert tuple(header) == COST_LOG_HEADER
    assert data_row[header.index("cache_hit")] == "false"


@pytest.mark.asyncio
async def test_gateway_timeout_handling() -> None:
    class SlowProvider:
        async def complete(self, request: LLMRequest):
            await asyncio.sleep(1.0)
            return await MockLLMProvider(derive_stream_seed(1, "mock_llm_rng")).complete(request)

    gw = LLMGateway(
        model_id="mock-llm-v1",
        prompt_version="v1",
        execution_mode="measurement",
        cost_budget=CostBudgetConfig(),
        timeout_seconds=0.01,
        provider=SlowProvider(),
    )
    req = LLMRequest(
        model_id="mock-llm-v1",
        prompt="x",
        prompt_version="v1",
        run_id="r",
        tick=0,
        agent_id="agent_0",
    )
    with pytest.raises(LLMTimeoutError):
        await gw.complete(req)


@pytest.mark.asyncio
async def test_gateway_retry_policy_eventually_succeeds() -> None:
    class FlakyProvider:
        def __init__(self) -> None:
            self.calls = 0

        async def complete(self, request: LLMRequest):
            self.calls += 1
            if self.calls < 3:
                raise RuntimeError("transient")
            return await MockLLMProvider(derive_stream_seed(2, "mock_llm_rng")).complete(request)

    provider = FlakyProvider()
    gw = LLMGateway(
        model_id="mock-llm-v1",
        prompt_version="v1",
        execution_mode="measurement",
        cost_budget=CostBudgetConfig(),
        timeout_seconds=5.0,
        provider=provider,
        max_retries=3,
        retry_backoff_seconds=0.0,
        run_dir=None,
    )
    req = LLMRequest(
        model_id="mock-llm-v1",
        prompt="x",
        prompt_version="v1",
        run_id="r",
        tick=0,
        agent_id="agent_0",
    )
    resp = await gw.complete(req)
    assert resp.cache_hit is False
    assert provider.calls == 3


def test_cost_per_run_and_per_agent_tick_tracking(tmp_path: Path) -> None:
    gate = CostGate(
        CostBudgetConfig(max_auto_spend_usd=10.0),
        run_dir=tmp_path,
        model_id="mock-llm-v1",
    )
    gate.record_observation(
        run_id="r",
        tick=0,
        agent_id="a0",
        model_id="mock-llm-v1",
        prompt_version="v1",
        input_tokens=1,
        output_tokens=1,
        latency_ms=0.0,
        cache_hit=False,
        cost_usd=1.5,
    )
    gate.record_observation(
        run_id="r",
        tick=0,
        agent_id="a0",
        model_id="mock-llm-v1",
        prompt_version="v1",
        input_tokens=1,
        output_tokens=1,
        latency_ms=0.0,
        cache_hit=False,
        cost_usd=0.5,
    )
    assert gate.cost_per_run == 2.0
    assert gate.actual_spend_usd == 2.0
    assert gate.cost_per_agent_tick("a0", 0) == 2.0
    assert gate.cost_per_agent_tick("a1", 0) == 0.0


def test_cost_gate_enforces_budget_when_track_cost_per_run_false(tmp_path: Path) -> None:
    gate = CostGate(
        CostBudgetConfig(max_auto_spend_usd=1.0, track_cost_per_run=False),
        run_dir=tmp_path,
        model_id="mock-llm-v1",
    )
    gate.record_observation(
        run_id="r",
        tick=0,
        agent_id="a0",
        model_id="mock-llm-v1",
        prompt_version="v1",
        input_tokens=1,
        output_tokens=1,
        latency_ms=0.0,
        cache_hit=False,
        cost_usd=0.6,
    )
    assert gate.cost_per_run == 0.0
    assert gate.actual_spend_usd == 0.6
    with pytest.raises(CostBudgetExceededError):
        gate.record_observation(
            run_id="r",
            tick=1,
            agent_id="a0",
            model_id="mock-llm-v1",
            prompt_version="v1",
            input_tokens=1,
            output_tokens=1,
            latency_ms=0.0,
            cache_hit=False,
            cost_usd=0.5,
        )
    assert gate.actual_spend_usd == 0.6


def test_cost_gate_rejects_negative_cost_usd(tmp_path: Path) -> None:
    gate = CostGate(
        CostBudgetConfig(max_auto_spend_usd=10.0),
        run_dir=tmp_path,
        model_id="mock-llm-v1",
    )
    gate.record_observation(
        run_id="r",
        tick=0,
        agent_id="a0",
        model_id="mock-llm-v1",
        prompt_version="v1",
        input_tokens=1,
        output_tokens=1,
        latency_ms=0.0,
        cache_hit=False,
        cost_usd=2.0,
    )
    with pytest.raises(ValueError, match="cost_usd must be >= 0"):
        gate.record_observation(
            run_id="r",
            tick=0,
            agent_id="a0",
            model_id="mock-llm-v1",
            prompt_version="v1",
            input_tokens=1,
            output_tokens=1,
            latency_ms=0.0,
            cache_hit=False,
            cost_usd=-1.0,
        )
    assert gate.actual_spend_usd == 2.0


def test_cost_logs_persist_in_tick_agent_order_with_matching_cost_per_run(
    tmp_path: Path,
) -> None:
    """CSV order and cost_per_run follow (tick, agent_id), not completion order."""
    gate = CostGate(
        CostBudgetConfig(max_auto_spend_usd=100.0),
        run_dir=tmp_path,
        model_id="mock-llm-v1",
    )
    # Completion order deliberately not sorted by agent_id.
    for agent_id, cost in (("agent_2", 1.0), ("agent_0", 2.0), ("agent_1", 3.0)):
        gate.record_observation(
            run_id="r",
            tick=0,
            agent_id=agent_id,
            model_id="mock-llm-v1",
            prompt_version="v1",
            input_tokens=1,
            output_tokens=1,
            latency_ms=0.0,
            cache_hit=False,
            cost_usd=cost,
        )
    path = tmp_path / "cost_logs.csv"
    with path.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert [r["agent_id"] for r in rows] == ["agent_0", "agent_1", "agent_2"]
    assert [float(r["cost_per_run"]) for r in rows] == [2.0, 5.0, 6.0]


def test_mock_llm_parent_seed_is_ledger_integer() -> None:
    seed = derive_stream_seed(42, "mock_llm_rng")
    provider = MockLLMProvider(seed)
    assert provider.parent_seed == seed
    # Random.getstate must not define scientific identity.
    assert not hasattr(MockLLMProvider, "_parent_seed_from_rng")


def test_metrics_log_record_still_constructible_for_logger_pipeline() -> None:
    record = MetricsEmittedLog(
        causal_trace_id="r:0:emit_metrics:-:0",
        run_id="r",
        tick=0,
        phase="emit_metrics",
        sequence_no=0,
        agent_id=None,
        payload={"duration_ms": 1.0, "cost_usd": 0.0},
    )
    assert record.record_type == "metrics_emitted"
