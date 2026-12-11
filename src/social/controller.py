from __future__ import annotations

import json
from pathlib import Path

from core.social_config import SocialV2Config, load_social_v2_config
from core.social_schemas import CreatePostAction
from environments.adapters.oasis_social_adapter import OasisSocialEnvironmentAdapter
from environments.social_topology import DirectedFollowerGraph
from modules.cognition.pipeline import PipelineCognitiveArchitecture
from modules.cognition.policy import CognitivePolicy
from modules.memory.social_memory import SocialFifoMemory
from modules.planning.cognitive_decision import RuleBasedDecisionComponents
from modules.planning.social_policy import SocialActionPlanner
from social.engine import SocialSimulationEngine


class SocialExperimentController:
    def __init__(
        self,
        config: SocialV2Config,
        runs_root: str | Path = "runs/social_v2",
        decision_components=None,
    ):
        self.config = config
        self.runs_root = Path(runs_root)
        self.decision_components = decision_components

    @classmethod
    def from_yaml(cls, path: str | Path, runs_root: str | Path = "runs/social_v2"):
        return cls(load_social_v2_config(path), runs_root)

    def run(self) -> Path:
        ids = self.config.population.resolved_ids()
        topo = DirectedFollowerGraph(ids, self.config.social_topology.following)
        env = OasisSocialEnvironmentAdapter(
            ids,
            topo,
            self.config.social_actions,
            topic=self.config.topic,
            max_feed_items=self.config.feed.max_items,
            backend=self.config.environment.backend,
            profiles=self.config.population.profiles,
        )
        if set(env.agent_ids) != set(ids):
            raise RuntimeError("environment population differs from configured population")
        base = self.runs_root / f"{self.config.experiment_id}_seed{self.config.simulation.seed}"
        run_dir = base
        index = 1
        while run_dir.exists():
            run_dir = base.with_name(f"{base.name}_run{index:03d}")
            index += 1
        run_dir.mkdir(parents=True, exist_ok=False)
        (run_dir / "social_config.json").write_text(
            json.dumps(self.config.model_dump(mode="json"), indent=2) + "\n"
        )
        for post in self.config.initial_posts:
            result = env.execute_action(
                CreatePostAction(agent_id=post.agent_id, content=post.content), -1
            )
            if not result.success:
                raise RuntimeError("failed to initialize scenario posts")
        cognition = (
            CognitivePolicy(self.config, self.decision_components or RuleBasedDecisionComponents())
            if self.config.cognitive_architecture.enabled
            else PipelineCognitiveArchitecture()
        )
        SocialSimulationEngine(
            self.config,
            env,
            cognition,
            run_dir,
            SocialFifoMemory(self.config.cognitive_processing.memory_capacity),
            SocialActionPlanner(self.config.social_actions),
        ).run()
        provenance = {
            "platform": "Social Cognitive Platform V2",
            "environment_backend": env.backend_name,
            "oasis_autonomous_decision_calls": env.autonomous_decision_calls,
            "configured_agent_ids": ids,
            "environment_agent_ids": list(env.agent_ids),
            "metrics_file": "social_evaluation.json",
        }
        provenance.update(
            {
                "cognitive_module_enabled": self.config.cognitive_architecture.enabled,
                "architecture_mode": self.config.cognitive_architecture.mode,
                "decision_backend": type(
                    self.decision_components or RuleBasedDecisionComponents()
                ).__name__
                if self.config.cognitive_architecture.enabled
                else "LegacyPipelineDecision",
                "goal_generator": "rule_based_contextual"
                if self.config.cognitive_architecture.enabled
                else None,
                "llm_used": False
                if not self.config.cognitive_architecture.enabled
                or type(self.decision_components or RuleBasedDecisionComponents())
                is RuleBasedDecisionComponents
                else None,
                "cognitive_contract_version": "1.0",
            }
        )
        (run_dir / "social_provenance.json").write_text(json.dumps(provenance, indent=2) + "\n")
        return run_dir
