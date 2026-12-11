"""Social V2 orchestration kernel. No Twitter-specific mutation rules live here."""

from __future__ import annotations

import json
import random
from pathlib import Path

from core.social_config import SocialV2Config
from core.social_protocols import SocialMemoryEngine, SocialPlanningEngine
from environments.adapters.oasis_social_adapter import OasisSocialEnvironmentAdapter
from modules.cognition.pipeline import PipelineCognitiveArchitecture
from modules.cognition.policy import CognitivePolicy
from modules.evaluation.cognitive_metrics import evaluate_cognition
from modules.evaluation.social_metrics import evaluate_social


class SocialSimulationEngine:
    def __init__(
        self,
        config: SocialV2Config,
        environment: OasisSocialEnvironmentAdapter,
        cognition: PipelineCognitiveArchitecture | CognitivePolicy,
        run_dir: str | Path,
        memory: SocialMemoryEngine,
        planner: SocialPlanningEngine,
    ):
        self.config = config
        self.environment = environment
        self.cognition = cognition
        self.memory = memory
        self.planner = planner
        self.run_dir = Path(run_dir)
        self.run_dir.mkdir(parents=True, exist_ok=True)
        self.traces = []
        self.results = []
        self.invalid_actions = 0
        self.rng = random.Random(config.simulation.seed)

    def run(self) -> dict:
        if isinstance(self.cognition, CognitivePolicy):
            return self._run_cognitive()
        return self._run_legacy()

    def _run_legacy(self) -> dict:
        ids = self.config.population.resolved_ids()
        with (
            (self.run_dir / "social_events.jsonl").open("w", encoding="utf-8") as ef,
            (self.run_dir / "cognitive_trace.jsonl").open("w", encoding="utf-8") as tf,
            (self.run_dir / "exposures.jsonl").open("w", encoding="utf-8") as xf,
        ):
            for tick in range(self.config.simulation.ticks):
                for aid in ids:
                    perception = self.environment.collect_perception(aid, tick)
                    memories = self.memory.retrieve(aid, perception, tick)
                    candidates = self.planner.candidates(aid, perception, memories, tick)
                    action, trace = self.cognition.process(perception, memories, candidates)
                    result = self.environment.execute_action(action, tick)
                    self.memory.store(aid, perception, action, result, tick)
                    if not result.success:
                        self.invalid_actions += 1
                    trace = trace.model_copy(update={"executed_success": result.success})
                    self.traces.append(trace)
                    self.results.append(result)
                    tf.write(json.dumps(trace.model_dump(mode="json")) + "\n")
                    for e in result.events:
                        ef.write(json.dumps(e.model_dump(mode="json")) + "\n")
            for x in self.environment.exposures:
                xf.write(json.dumps(x) + "\n")
        metrics = evaluate_social(
            self.environment.events,
            self.environment.exposures,
            ids,
            self.traces,
            self.invalid_actions,
        )
        (self.run_dir / "social_evaluation.json").write_text(
            json.dumps(metrics, indent=2) + "\n", encoding="utf-8"
        )
        (self.run_dir / "social_snapshot.json").write_text(
            json.dumps(self.environment.snapshot(), indent=2) + "\n", encoding="utf-8"
        )
        return metrics

    def _run_cognitive(self) -> dict:
        """Nine barrier-separated phases. No agent sees another's same-tick proposal."""
        ids = self.config.population.resolved_ids()
        phase_order = [
            "collect_perceptions",
            "retrieve_memories",
            "propose_actions",
            "validate_actions",
            "execute_actions",
            "store_and_reconcile",
            "observe_behavior",
            "emit_metrics",
            "step_world",
        ]
        with (
            (self.run_dir / "cognitive_trace.jsonl").open("w", encoding="utf-8") as tf,
            (self.run_dir / "cognitive_states.jsonl").open("w", encoding="utf-8") as sf,
            (self.run_dir / "goal_events.jsonl").open("w", encoding="utf-8") as gf,
            (self.run_dir / "decision_contexts.jsonl").open("w", encoding="utf-8") as pf,
            (self.run_dir / "tick_metrics.jsonl").open("w", encoding="utf-8") as mf,
        ):
            for tick in range(self.config.simulation.ticks):
                perceptions = {aid: self.environment.collect_perception(aid, tick) for aid in ids}
                structured = getattr(self.memory, "retrieve_records", None)
                memories = {
                    aid: (
                        structured(aid, perceptions[aid], tick)
                        if structured
                        else self.memory.retrieve(aid, perceptions[aid], tick)
                    )
                    for aid in ids
                }
                proposals = {}
                for aid in ids:
                    texts = [m.text if hasattr(m, "text") else m for m in memories[aid]]
                    allowed = self.planner.candidates(aid, perceptions[aid], texts, tick)
                    proposals[aid], _ = self.cognition.propose(
                        aid, perceptions[aid], memories[aid], tick, allowed
                    )
                proposed_goals = {aid: self.cognition.states.get(aid).current_goal for aid in ids}
                for aid in ids:
                    pf.write(
                        json.dumps(
                            {
                                "probe_id": f"{aid}:tick:{tick}",
                                "context": self.cognition.pending_context(aid).model_dump(
                                    mode="json"
                                ),
                                "acceptable_actions": [],
                                "label_origin": "unlabeled",
                            },
                            ensure_ascii=False,
                        )
                        + "\n"
                    )
                validations = {
                    aid: self.environment.validate_action(a) for aid, a in proposals.items()
                }
                execution_order = list(ids)
                if self.config.simulation.activation_order == "shuffled":
                    self.rng.shuffle(execution_order)
                results = {
                    aid: self.environment.execute_action(proposals[aid], tick)
                    for aid in execution_order
                }
                tick_traces = []
                for aid in ids:
                    result = results[aid]
                    self.memory.store(aid, perceptions[aid], proposals[aid], result, tick)
                    trace = self.cognition.observe_result(result)
                    if not validations[aid].accepted and result.success:
                        raise RuntimeError(
                            "environment accepted an action rejected by pre-validation"
                        )
                    self.invalid_actions += not result.success
                    self.traces.append(trace)
                    self.results.append(result)
                    tick_traces.append(trace)
                    tf.write(json.dumps(trace.model_dump(mode="json"), ensure_ascii=False) + "\n")
                    state = self.cognition.states.get(aid)
                    sf.write(
                        json.dumps(
                            {"tick": tick, "state": state.model_dump(mode="json")},
                            ensure_ascii=False,
                        )
                        + "\n"
                    )
                    for event_type, happened in (
                        ("generated", trace.goal_generated),
                        ("completed", trace.goal_completed),
                        ("expired", trace.goal_expired),
                    ):
                        if happened:
                            gf.write(
                                json.dumps(
                                    {
                                        "tick": tick,
                                        "agent_id": aid,
                                        "event": event_type,
                                        "goal": (
                                            proposed_goals[aid]
                                            if event_type == "generated"
                                            else state.current_goal
                                        ).model_dump(mode="json"),
                                    },
                                    ensure_ascii=False,
                                )
                                + "\n"
                            )
                observation = {
                    "event_count": sum(len(r.events) for r in results.values()),
                    "failed_actions": sum(not r.success for r in results.values()),
                }
                mf.write(
                    json.dumps(
                        {
                            "tick": tick,
                            "phases": phase_order,
                            "execution_order": execution_order,
                            "behavior": observation,
                            "cognition_cumulative": evaluate_cognition(self.traces),
                        }
                    )
                    + "\n"
                )
                # step_world: social actions have already updated the shared environment;
                # advancing the loop clock makes those updates visible next tick.
        for filename, rows in (
            ("social_events.jsonl", [e.model_dump(mode="json") for e in self.environment.events]),
            ("exposures.jsonl", self.environment.exposures),
        ):
            with (self.run_dir / filename).open("w", encoding="utf-8") as stream:
                for row in rows:
                    stream.write(json.dumps(row, ensure_ascii=False) + "\n")
        metrics = evaluate_social(
            self.environment.events,
            self.environment.exposures,
            ids,
            self.traces,
            self.invalid_actions,
        )
        cognitive_metrics = evaluate_cognition(self.traces)
        metrics["cognition"] = cognitive_metrics
        for filename, data in (
            ("social_evaluation.json", metrics),
            ("cognitive_evaluation.json", cognitive_metrics),
            ("social_snapshot.json", self.environment.snapshot()),
            ("cognitive_snapshot.json", self.cognition.states.snapshot()),
        ):
            (self.run_dir / filename).write_text(
                json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
        return metrics
