"""Paired architecture experiments with operational metrics and exact sign tests."""

from __future__ import annotations

import csv
import json
import math
from pathlib import Path
from statistics import mean, stdev

from core.social_config import SocialV2Config
from social.controller import SocialExperimentController

METRICS = (
    "goal_completion_rate_started",
    "goal_step_alignment_rate",
    "execution_validity_rate",
    "coordination_error_rate",
    "component_call_count",
    "mean_latency_ms",
    "architecture_switch_count",
    "goals_expired",
)


def paired_sign_test(left: list[float], right: list[float]) -> dict:
    if len(left) != len(right):
        raise ValueError("paired observations must have equal length")
    positive = sum(a > b for a, b in zip(left, right))
    negative = sum(a < b for a, b in zip(left, right))
    n = positive + negative
    p = (
        min(1.0, 2 * sum(math.comb(n, k) for k in range(min(positive, negative) + 1)) / 2**n)
        if n
        else 1.0
    )
    return {
        "n_pairs": len(left),
        "non_tied_pairs": n,
        "positive": positive,
        "negative": negative,
        "p_two_sided": p,
        "mean_paired_difference": mean([a - b for a, b in zip(left, right)]) if left else None,
    }


def holm_adjust(p_values: list[float]) -> list[float]:
    adjusted = [1.0] * len(p_values)
    running = 0.0
    for rank, index in enumerate(sorted(range(len(p_values)), key=lambda i: p_values[i])):
        running = max(running, min(1.0, (len(p_values) - rank) * p_values[index]))
        adjusted[index] = running
    return adjusted


def run_comparison(config: SocialV2Config, output_root: str | Path) -> Path:
    if config.simulation.activation_order != "shuffled":
        raise ValueError("paired multi-seed comparison requires activation_order=shuffled")
    output = Path(output_root)
    output.mkdir(parents=True, exist_ok=False)
    rows = []
    for seed in config.cognitive_benchmark.seeds:
        for mode in config.cognitive_benchmark.modes:
            data = config.model_dump(mode="json")
            data["experiment_id"] = f"{config.experiment_id}_{mode}"
            data["simulation"]["seed"] = seed
            data["cognitive_architecture"].update(
                {
                    "enabled": True,
                    "mode": "dynamic" if mode == "dynamic" else "fixed",
                    "type": "pipeline" if mode == "dynamic" else mode,
                }
            )
            cfg = SocialV2Config.model_validate(data)
            run_dir = SocialExperimentController(cfg, output / "runs").run()
            metrics = json.loads(
                (run_dir / "cognitive_evaluation.json").read_text(encoding="utf-8")
            )
            rows.append(
                {
                    "mode": mode,
                    "seed": seed,
                    "run_dir": str(run_dir.relative_to(output)),
                    **{key: metrics[key] for key in METRICS},
                }
            )
    with (output / "paired_runs.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    summary = {}
    for mode in config.cognitive_benchmark.modes:
        selected = [r for r in rows if r["mode"] == mode]
        summary[mode] = {}
        for key in METRICS:
            values = [r[key] for r in selected if r[key] is not None]
            summary[mode][key] = {
                "n": len(values),
                "mean": mean(values) if values else None,
                "sample_sd": stdev(values) if len(values) > 1 else None,
            }
    tests = []
    # Predeclared primary endpoint. Holm is applied to this one family only.
    endpoint = "goal_completion_rate_started"
    if "pipeline" in config.cognitive_benchmark.modes:
        baseline = {r["seed"]: r[endpoint] for r in rows if r["mode"] == "pipeline"}
        for mode in config.cognitive_benchmark.modes:
            if mode == "pipeline":
                continue
            other = {r["seed"]: r[endpoint] for r in rows if r["mode"] == mode}
            paired = [
                s
                for s in config.cognitive_benchmark.seeds
                if baseline[s] is not None and other[s] is not None
            ]
            tests.append(
                {
                    "comparison": f"{mode} - pipeline",
                    "endpoint": endpoint,
                    **paired_sign_test([other[s] for s in paired], [baseline[s] for s in paired]),
                }
            )
    for item, adjusted in zip(tests, holm_adjust([item["p_two_sided"] for item in tests])):
        item["p_holm"] = adjusted
    report = {
        "summary": summary,
        "paired_tests": tests,
        "controls": "Same seed, topic, population, initial state, actions, components and budgets per pair.",
        "limitations": [
            "Rule-based reference components, no real LLM calls; these are engineering benchmark outputs.",
            "Seeds vary execution order, not subjects or semantic task diversity.",
            "Different architectures generate different social trajectories and possibly different goals.",
            "Goal completion is operational; it is not independent semantic decision quality.",
            "Pipeline and Parallel have the same weighted scoring function; equal behavior is expected.",
            "Sign tests have limited power with few non-tied pairs; absence of significance is not equivalence.",
            "Latency includes thread scheduling and runtime noise; it is descriptive only.",
        ],
    }
    (output / "comparison.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    (output / "benchmark_config.json").write_text(
        config.model_dump_json(indent=2) + "\n", encoding="utf-8"
    )
    return output
