"""LLM gateway, model registry, exact-match cache, CostGate, MockLLMProvider.

Sole writer of ``cost_logs.csv``. Engine and replay must not call this module.
Semantic cache is not implemented in any MVP mode (CONTRACTS.md §24 / §22.4).

MockLLM determinism: outputs are derived from the ledger ``mock_llm_rng`` parent
seed plus the frozen exact-match cache identity
``(model_id, prompt, prompt_version)``. The parent stream is not consumed in
call-order; concurrent scheduling cannot permute results for the same seed and
exact-cache identity.
"""

from __future__ import annotations

import asyncio
import csv
import hashlib
import random
import threading
import time
from concurrent.futures import Future as ConcurrentFuture
from dataclasses import dataclass
from pathlib import Path
from typing import Final, Protocol

from core.config import CostBudgetConfig, ExecutionMode, ExperimentConfig, SimulationConfig
from core.ledger import derive_stream_seed
from core.schemas import CostLogRow, LLMRequest, LLMResponse

# ---------------------------------------------------------------------------
# Model registry (CONTRACTS.md §24.1)
# ---------------------------------------------------------------------------

PINNED_MODEL_IDS: Final[tuple[str, ...]] = ("mock-llm-v1",)

# Names that must fail loudly — never silently rewritten to a pinned id.
DEPRECATED_OR_ALIASED_MODEL_IDS: Final[frozenset[str]] = frozenset(
    {
        "mock-llm",
        "mock_llm",
        "mock_llm_v1",
        "mock-llm-latest",
        "mock-llm-v1-alias",
    }
)

COST_LOG_FILENAME: Final[str] = "cost_logs.csv"
COST_LOG_HEADER: Final[tuple[str, ...]] = (
    "run_id",
    "tick",
    "agent_id",
    "model_id",
    "prompt_version",
    "input_tokens",
    "output_tokens",
    "latency_ms",
    "cost_usd",
    "cost_per_run",
    "cost_per_agent_tick",
    "cache_hit",
    "observation_unit",
)

DEFAULT_MAX_RETRIES: Final[int] = 2
DEFAULT_RETRY_BACKOFF_SECONDS: Final[float] = 0.01

# Mock provider: zero USD; never trips CostGate spend ceiling.
MOCK_USD_PER_1K_INPUT: Final[float] = 0.0
MOCK_USD_PER_1K_OUTPUT: Final[float] = 0.0
# Dry-run estimator uses these rates for non-mock pinned models (none yet).
DEFAULT_USD_PER_1K_INPUT: Final[float] = 0.001
DEFAULT_USD_PER_1K_OUTPUT: Final[float] = 0.002


class ModelNotAllowedError(ValueError):
    """Unknown, deprecated, or aliased ``model_id`` rejected at gateway init."""


class LLMTimeoutError(TimeoutError):
    """Provider call exceeded ``timeout_seconds``."""


class ProviderError(RuntimeError):
    """Non-timeout provider failure after retries."""


class CostBudgetExceededError(RuntimeError):
    """Projected or actual spend would exceed ``max_auto_spend_usd``."""


class LLMProvider(Protocol):
    """Narrow provider protocol injected into the gateway."""

    async def complete(self, request: LLMRequest) -> LLMResponse: ...


def verify_pinned_model_id(model_id: str) -> str:
    """Fail loudly for absent, aliased, or deprecated model ids."""
    if not model_id:
        raise ModelNotAllowedError("model_id must be non-empty")
    if model_id in DEPRECATED_OR_ALIASED_MODEL_IDS:
        raise ModelNotAllowedError(
            f"model_id {model_id!r} is deprecated or aliased; "
            f"use a pinned id from {PINNED_MODEL_IDS}"
        )
    if model_id not in PINNED_MODEL_IDS:
        raise ModelNotAllowedError(
            f"unknown model_id {model_id!r}; pinned registry={PINNED_MODEL_IDS}"
        )
    return model_id


def exact_match_cache_key(model_id: str, prompt: str, prompt_version: str) -> str:
    """SHA-256 of ``(model_id, prompt, prompt_version)`` (CONTRACTS.md §24.2)."""
    payload = f"{model_id}\0{prompt}\0{prompt_version}".encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


class MockLLMProvider:
    """Deterministic mock LLM driven by the ledger ``mock_llm_rng`` parent seed.

    ``parent_seed`` must be the integer from
    ``derive_stream_seed(run_seed, "mock_llm_rng")``. Output draws use a child
    ``random.Random`` derived by SHA-256 from
    ``(parent_seed, model_id, prompt, prompt_version)`` — the same identity as
    the frozen exact-match cache key (CONTRACTS.md §24.2), plus the ledger
    parent seed. ``agent_id`` / ``tick`` are intentionally excluded so
    exploration single-flight cannot become leader-dependent. Python
    ``Random.getstate()`` is never part of scientific identity.
    """

    def __init__(self, parent_seed: int) -> None:
        self._parent_seed = int(parent_seed)

    @property
    def parent_seed(self) -> int:
        return self._parent_seed

    def _request_rng(self, request: LLMRequest) -> random.Random:
        # Must match exact_match_cache_key identity fields (+ parent seed).
        payload = (
            f"{self._parent_seed}\0{request.model_id}\0"
            f"{request.prompt}\0{request.prompt_version}"
        ).encode("utf-8")
        child = int.from_bytes(hashlib.sha256(payload).digest()[:8], "big") & (
            0x7FFF_FFFF_FFFF_FFFF
        )
        return random.Random(child)

    async def complete(self, request: LLMRequest) -> LLMResponse:
        started = time.perf_counter()
        rng = self._request_rng(request)
        choice = rng.randrange(3)
        noise = rng.random()
        texts = (
            "ACTION: wait",
            "ACTION: move",
            "ACTION: speak hello",
        )
        text = f"{texts[choice]} | prompt_len={len(request.prompt)} | n={noise:.6f}"
        input_tokens = max(1, len(request.prompt) // 4)
        output_tokens = max(1, len(text) // 4)
        latency_ms = (time.perf_counter() - started) * 1000.0
        return LLMResponse(
            text=text,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            latency_ms=latency_ms,
            cache_hit=False,
        )


@dataclass(frozen=True, slots=True)
class _PendingCostObservation:
    """Buffered cost row prior to deterministic CSV flush."""

    run_id: str
    tick: int
    agent_id: str
    model_id: str
    prompt_version: str
    input_tokens: int
    output_tokens: int
    latency_ms: float
    cost_usd: float
    cache_hit: bool
    # Insertion index among equal (tick, agent_id) for stable deterministic ties.
    buffer_seq: int


class CostGate:
    """Per-observation cost accounting and sole ``cost_logs.csv`` writer.

    Observations may arrive in concurrent completion order. Persisted CSV rows
    and their ``cost_per_run`` cumulatives are always rewritten in deterministic
    ``(tick, agent_id, buffer_seq)`` order under the CostGate lock. Budget
    enforcement uses completion order of accepted observations (thread-safe).
    """

    def __init__(
        self,
        budget: CostBudgetConfig,
        run_dir: str | Path | None = None,
        *,
        model_id: str = "mock-llm-v1",
    ) -> None:
        self._budget = budget
        self._run_dir = Path(run_dir) if run_dir is not None else None
        self._model_id = model_id
        self._lock = threading.Lock()
        # Actual cumulative spend always accumulates for budget enforcement.
        self._actual_spend_usd = 0.0
        # Reporting fields may be suppressed by track_* flags.
        self._reported_cost_per_run = 0.0
        self._per_agent_tick: dict[tuple[str, int], float] = {}
        self._pending: list[_PendingCostObservation] = []
        self._next_buffer_seq = 0
        if self._run_dir is not None:
            self._run_dir.mkdir(parents=True, exist_ok=True)

    @property
    def cost_per_run(self) -> float:
        """Reported running total (0 when ``track_cost_per_run`` is False)."""
        with self._lock:
            return self._reported_cost_per_run

    @property
    def actual_spend_usd(self) -> float:
        """Cumulative actual spend used for ``max_auto_spend_usd`` enforcement."""
        with self._lock:
            return self._actual_spend_usd

    def cost_per_agent_tick(self, agent_id: str, tick: int) -> float:
        with self._lock:
            return self._per_agent_tick.get((agent_id, tick), 0.0)

    @property
    def cost_logs_path(self) -> Path | None:
        if self._run_dir is None:
            return None
        return self._run_dir / COST_LOG_FILENAME

    def estimate_dry_run(
        self,
        *,
        n_agents: int,
        n_ticks: int,
        estimated_input_tokens_per_call: int = 128,
        estimated_output_tokens_per_call: int = 64,
        model_id: str | None = None,
    ) -> float:
        """Return estimated USD for ``n_agents * n_ticks`` observation units.

        Does not write ``cost_logs.csv``.
        """
        if n_agents < 0 or n_ticks < 0:
            raise ValueError("n_agents and n_ticks must be >= 0")
        mid = model_id or self._model_id
        calls = n_agents * n_ticks
        per_call = _estimate_call_usd(
            mid,
            estimated_input_tokens_per_call,
            estimated_output_tokens_per_call,
        )
        return float(calls * per_call)

    def record_observation(
        self,
        *,
        run_id: str,
        tick: int,
        agent_id: str,
        model_id: str,
        prompt_version: str,
        input_tokens: int,
        output_tokens: int,
        latency_ms: float,
        cache_hit: bool,
        cost_usd: float | None = None,
    ) -> CostLogRow:
        """Account one agent-tick observation and persist ``cost_logs.csv``."""
        unit_cost = (
            float(cost_usd)
            if cost_usd is not None
            else _estimate_call_usd(model_id, input_tokens, output_tokens)
        )
        if unit_cost < 0.0:
            raise ValueError("cost_usd must be >= 0; negative costs are rejected")

        with self._lock:
            projected = self._actual_spend_usd + unit_cost
            if projected > self._budget.max_auto_spend_usd:
                raise CostBudgetExceededError(
                    f"cost {projected} would exceed max_auto_spend_usd="
                    f"{self._budget.max_auto_spend_usd}"
                )
            self._actual_spend_usd = projected
            if self._budget.track_cost_per_run:
                self._reported_cost_per_run = self._actual_spend_usd
            else:
                self._reported_cost_per_run = 0.0

            key = (agent_id, tick)
            if self._budget.track_cost_per_agent_tick:
                prior = self._per_agent_tick.get(key, 0.0)
                agent_tick_total = prior + unit_cost
            else:
                agent_tick_total = 0.0
            self._per_agent_tick[key] = agent_tick_total

            pending = _PendingCostObservation(
                run_id=run_id,
                tick=tick,
                agent_id=agent_id,
                model_id=model_id,
                prompt_version=prompt_version,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                latency_ms=latency_ms,
                cost_usd=unit_cost,
                cache_hit=cache_hit,
                buffer_seq=self._next_buffer_seq,
            )
            self._next_buffer_seq += 1
            self._pending.append(pending)
            rows = self._materialize_rows_locked()
            self._rewrite_csv_locked(rows)
            materialized_by_seq = {
                p.buffer_seq: r
                for p, r in zip(
                    sorted(
                        self._pending,
                        key=lambda item: (item.tick, item.agent_id, item.buffer_seq),
                    ),
                    rows,
                    strict=True,
                )
            }
            return materialized_by_seq[pending.buffer_seq]

    def _materialize_rows_locked(self) -> list[CostLogRow]:
        ordered = sorted(self._pending, key=lambda p: (p.tick, p.agent_id, p.buffer_seq))
        rows: list[CostLogRow] = []
        cumulative = 0.0
        # Rebuild per-agent-tick totals in deterministic persist order for CSV
        # cost_per_agent_tick column (in-memory map already updated on accept).
        per_agent_tick_csv: dict[tuple[str, int], float] = {}
        for pending in ordered:
            cumulative += pending.cost_usd
            reported_run = cumulative if self._budget.track_cost_per_run else 0.0
            key = (pending.agent_id, pending.tick)
            if self._budget.track_cost_per_agent_tick:
                per_agent_tick_csv[key] = per_agent_tick_csv.get(key, 0.0) + pending.cost_usd
                agent_tick_total = per_agent_tick_csv[key]
            else:
                agent_tick_total = 0.0
            rows.append(
                CostLogRow(
                    run_id=pending.run_id,
                    tick=pending.tick,
                    agent_id=pending.agent_id,
                    model_id=pending.model_id,
                    prompt_version=pending.prompt_version,
                    input_tokens=pending.input_tokens,
                    output_tokens=pending.output_tokens,
                    latency_ms=pending.latency_ms,
                    cost_usd=pending.cost_usd,
                    cost_per_run=reported_run,
                    cost_per_agent_tick=agent_tick_total,
                    cache_hit=pending.cache_hit,
                    observation_unit="agent_tick",
                )
            )
        return rows

    def _rewrite_csv_locked(self, rows: list[CostLogRow]) -> None:
        if self._run_dir is None:
            return
        path = self._run_dir / COST_LOG_FILENAME
        with path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(COST_LOG_HEADER))
            writer.writeheader()
            for row in rows:
                payload = row.model_dump(mode="json")
                payload["cache_hit"] = "true" if row.cache_hit else "false"
                writer.writerow({key: payload[key] for key in COST_LOG_HEADER})


class LLMGateway:
    """Pinned-model gateway with cache, retries, timeout, and cost tracking."""

    def __init__(
        self,
        *,
        model_id: str,
        prompt_version: str,
        execution_mode: ExecutionMode,
        cost_budget: CostBudgetConfig,
        timeout_seconds: float,
        provider: LLMProvider | None = None,
        mock_llm_parent_seed: int | None = None,
        run_seed: int | None = None,
        run_dir: str | Path | None = None,
        max_retries: int = DEFAULT_MAX_RETRIES,
        retry_backoff_seconds: float = DEFAULT_RETRY_BACKOFF_SECONDS,
    ) -> None:
        self._model_id = verify_pinned_model_id(model_id)
        self._prompt_version = prompt_version
        self._execution_mode = execution_mode
        self._timeout_seconds = timeout_seconds
        self._max_retries = max_retries
        self._retry_backoff_seconds = retry_backoff_seconds
        self._cache_enabled = execution_mode == "exploration"
        self._cache: dict[str, LLMResponse] = {}
        # Thread-safe single-flight: MockLLMPolicy.propose runs gateway.complete
        # via asyncio.run() on Phase-5 worker threads (one loop per call). Loop-
        # bound asyncio.Lock / asyncio.Future would raise cross-loop errors.
        self._cache_lock = threading.Lock()
        self._inflight: dict[str, ConcurrentFuture[LLMResponse]] = {}
        self.cost_gate = CostGate(cost_budget, run_dir, model_id=self._model_id)

        if provider is not None:
            self._provider = provider
        else:
            parent_seed = mock_llm_parent_seed
            if parent_seed is None and run_seed is not None:
                parent_seed = derive_stream_seed(run_seed, "mock_llm_rng")
            if parent_seed is None:
                raise ValueError(
                    "MockLLMProvider requires mock_llm_parent_seed or run_seed "
                    "to derive the mock_llm_rng stream"
                )
            self._provider = MockLLMProvider(parent_seed)

    @classmethod
    def from_configs(
        cls,
        experiment: ExperimentConfig,
        simulation: SimulationConfig,
        *,
        run_dir: str | Path | None = None,
        mock_llm_parent_seed: int | None = None,
        run_seed: int | None = None,
    ) -> LLMGateway:
        """Construct a gateway from frozen experiment/simulation configs.

        ``run_seed`` or ``mock_llm_parent_seed`` must be supplied explicitly.
        Silent fallback to ``experiment.run_seeds[0]`` is rejected so multi-seed
        runs cannot accidentally bind the first seed's MockLLM stream.
        """
        if run_seed is None and mock_llm_parent_seed is None:
            raise ValueError(
                "LLMGateway.from_configs requires explicit run_seed or "
                "mock_llm_parent_seed; refusing silent experiment.run_seeds[0] "
                "fallback"
            )
        return cls(
            model_id=experiment.model_id,
            prompt_version=experiment.prompt_version,
            execution_mode=simulation.execution_mode,
            cost_budget=simulation.cost_budget,
            timeout_seconds=simulation.timeout_seconds,
            run_dir=run_dir,
            mock_llm_parent_seed=mock_llm_parent_seed,
            run_seed=run_seed,
        )

    @property
    def model_id(self) -> str:
        return self._model_id

    @property
    def cache_enabled(self) -> bool:
        return self._cache_enabled

    async def complete(self, request: LLMRequest) -> LLMResponse:
        """Execute one LLM observation unit with cache / retry / cost logging."""
        if request.model_id != self._model_id:
            raise ModelNotAllowedError(
                f"request model_id {request.model_id!r} != gateway pin "
                f"{self._model_id!r}"
            )

        if not self._cache_enabled:
            response = await self._complete_with_retry(request)
            if response.cache_hit:
                response = response.model_copy(update={"cache_hit": False})
            self._record_cost(request, response, cache_hit=False)
            return response

        return await self._complete_with_exact_cache(request)

    async def _complete_with_exact_cache(self, request: LLMRequest) -> LLMResponse:
        """Exploration exact-match cache with per-key single-flight.

        Coordination uses ``threading.Lock`` + ``concurrent.futures.Future`` so
        concurrent ``asyncio.run`` loops from sync ``MockLLMPolicy.propose``
        (Phase-5 worker threads) share one cache without cross-loop binding.
        """
        cache_key = exact_match_cache_key(
            request.model_id, request.prompt, request.prompt_version
        )
        leader = False
        future: ConcurrentFuture[LLMResponse]

        with self._cache_lock:
            cached = self._cache.get(cache_key)
            if cached is not None:
                hit = cached.model_copy(update={"cache_hit": True, "latency_ms": 0.0})
                self._record_cost(request, hit, cache_hit=True, cost_usd=0.0)
                return hit

            existing = self._inflight.get(cache_key)
            if existing is not None:
                future = existing
            else:
                future = ConcurrentFuture()
                self._inflight[cache_key] = future
                leader = True

        if not leader:
            shared = await asyncio.wrap_future(future)
            hit = shared.model_copy(update={"cache_hit": True, "latency_ms": 0.0})
            self._record_cost(request, hit, cache_hit=True, cost_usd=0.0)
            return hit

        try:
            response = await self._complete_with_retry(request)
            stored = response.model_copy(update={"cache_hit": False})
            with self._cache_lock:
                self._cache[cache_key] = stored
                if not future.done():
                    future.set_result(stored)
                self._inflight.pop(cache_key, None)
            self._record_cost(request, stored, cache_hit=False)
            return stored
        except BaseException as exc:
            with self._cache_lock:
                if not future.done():
                    future.set_exception(exc)
                self._inflight.pop(cache_key, None)
            raise

    def _record_cost(
        self,
        request: LLMRequest,
        response: LLMResponse,
        *,
        cache_hit: bool,
        cost_usd: float | None = None,
    ) -> None:
        self.cost_gate.record_observation(
            run_id=request.run_id,
            tick=request.tick,
            agent_id=request.agent_id,
            model_id=request.model_id,
            prompt_version=request.prompt_version,
            input_tokens=response.input_tokens,
            output_tokens=response.output_tokens,
            latency_ms=response.latency_ms,
            cache_hit=cache_hit,
            cost_usd=cost_usd,
        )

    async def _complete_with_retry(self, request: LLMRequest) -> LLMResponse:
        attempts = self._max_retries + 1
        last_error: BaseException | None = None
        for attempt in range(attempts):
            try:
                return await asyncio.wait_for(
                    self._provider.complete(request),
                    timeout=self._timeout_seconds,
                )
            except asyncio.TimeoutError as exc:
                raise LLMTimeoutError(
                    f"LLM call timed out after {self._timeout_seconds}s"
                ) from exc
            except LLMTimeoutError:
                raise
            except Exception as exc:  # noqa: BLE001 — classified below
                last_error = exc
                if attempt + 1 >= attempts:
                    break
                await asyncio.sleep(self._retry_backoff_seconds * (attempt + 1))
        assert last_error is not None
        raise ProviderError(
            f"provider failed after {attempts} attempts: {last_error}"
        ) from last_error


def _estimate_call_usd(model_id: str, input_tokens: int, output_tokens: int) -> float:
    if model_id == "mock-llm-v1":
        in_rate, out_rate = MOCK_USD_PER_1K_INPUT, MOCK_USD_PER_1K_OUTPUT
    else:
        in_rate, out_rate = DEFAULT_USD_PER_1K_INPUT, DEFAULT_USD_PER_1K_OUTPUT
    return (input_tokens / 1000.0) * in_rate + (output_tokens / 1000.0) * out_rate


__all__ = [
    "COST_LOG_FILENAME",
    "COST_LOG_HEADER",
    "CostBudgetExceededError",
    "CostGate",
    "DEPRECATED_OR_ALIASED_MODEL_IDS",
    "LLMGateway",
    "LLMProvider",
    "LLMTimeoutError",
    "ModelNotAllowedError",
    "MockLLMProvider",
    "PINNED_MODEL_IDS",
    "ProviderError",
    "exact_match_cache_key",
    "verify_pinned_model_id",
]
