"""Architecture comparisons on identical frozen decision inputs, with optional labels."""

from __future__ import annotations

import csv
import json
import time
from pathlib import Path
from typing import Literal

from core.cognitive_config import ActionName
from core.cognitive_schemas import CognitiveModel
from core.social_config import SocialV2Config
from modules.cognition.architecture import build_architectures
from modules.cognition.context import DecisionContext
from modules.cognition.contracts import DecisionComponents


class ReferenceAction(CognitiveModel):
    action_type: ActionName
    target_post_id: str | None = None


class DecisionProbe(CognitiveModel):
    probe_id: str
    context: DecisionContext
    acceptable_actions: tuple[ReferenceAction, ...] = ()
    label_origin: Literal["unlabeled", "engineering_fixture", "human_annotation"] = "unlabeled"


def evaluate_probes(
    config: SocialV2Config,
    probes_path: str | Path,
    output: str | Path,
    components: DecisionComponents,
) -> Path:
    """Never call the environment, update agent state, or equate a proposal with success."""
    probes = [
        DecisionProbe.model_validate_json(line)
        for line in Path(probes_path).read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    if not probes or len({p.probe_id for p in probes}) != len(probes):
        raise ValueError("probe set must be nonempty with unique IDs")
    architectures = build_architectures(config.cognitive_processing, config.cognitive_architecture)
    rows = []
    for probe in probes:
        context = probe.context
        if (
            context.state.agent_id != context.agent_id
            or context.perception.agent_id != context.agent_id
        ):
            raise ValueError("probe actor fields disagree")
        for name, architecture in architectures.items():
            start = time.perf_counter()
            result = architecture.run(context.model_copy(deep=True), components)
            issues = components.review_action(context, result.action)
            candidate = ReferenceAction(
                action_type=result.action.action_type,
                target_post_id=getattr(result.action, "target_post_id", None),
            )
            labeled = bool(probe.acceptable_actions) and probe.label_origin != "unlabeled"
            rows.append(
                {
                    "probe_id": probe.probe_id,
                    "architecture": name,
                    "action_type": candidate.action_type,
                    "target_post_id": candidate.target_post_id,
                    "reference_match": candidate in probe.acceptable_actions if labeled else None,
                    "label_origin": probe.label_origin,
                    "review_issues": ";".join(issues),
                    "component_calls": result.component_calls + 1,
                    "latency_ms": (time.perf_counter() - start) * 1000,
                }
            )
    destination = Path(output)
    destination.mkdir(parents=True, exist_ok=False)
    with (destination / "probe_results.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    summary = {}
    for name in architectures:
        selected = [r for r in rows if r["architecture"] == name]
        labeled = [r for r in selected if r["reference_match"] is not None]
        summary[name] = {
            "probes": len(selected),
            "labeled_probes": len(labeled),
            "reference_action_agreement": sum(r["reference_match"] for r in labeled) / len(labeled)
            if labeled
            else None,
            "mean_component_calls": sum(r["component_calls"] for r in selected) / len(selected),
        }
    report = {
        "summary": summary,
        "label_origins": sorted({p.label_origin for p in probes}),
        "interpretation": "Engineering fixtures check plumbing, not empirical human-level decision quality. "
        "Use blinded independent human annotations on held-out contexts for research.",
        "execution_success": "not_measured_offline",
    }
    (destination / "probe_evaluation.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8"
    )
    return destination
