"""Configuration for Social Cognitive Platform V2."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

from core.cognitive_config import (
    AgentCognitiveInitialConfig,
    BenchmarkConfig,
    CognitiveArchitectureConfig,
    GoalConfig,
    ProcessingConfig,
)


class Cfg(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class SocialActionsConfig(Cfg):
    create_post: bool = True
    reply: bool = True
    like: bool = True
    repost: bool = True
    quote_post: bool = True
    follow: bool = False
    unfollow: bool = False
    no_op: bool = True

    def enabled(self, action_type: str) -> bool:
        field = {"like_post": "like"}.get(action_type, action_type)
        return bool(getattr(self, field))


class SocialTopologyConfig(Cfg):
    type: Literal["directed_static"] = "directed_static"
    dynamic: bool = False
    following: dict[str, list[str]] = Field(default_factory=dict)


class FeedConfig(Cfg):
    ranking: Literal["chronological"] = "chronological"
    max_items: int = 50


class SocialEnvironmentConfig(Cfg):
    type: Literal["oasis_twitter"] = "oasis_twitter"
    backend: Literal["auto", "oasis", "in_memory"] = "auto"
    oasis_version: str = "0.2.5"


class PopulationConfig(Cfg):
    size: int = 5
    agent_ids: list[str] = Field(default_factory=list)
    profiles: dict[str, dict[str, str]] = Field(default_factory=dict)

    @model_validator(mode="after")
    def ids(self):
        ids = self.agent_ids or [f"agent_{i}" for i in range(self.size)]
        if len(ids) != self.size or len(set(ids)) != len(ids):
            raise ValueError("population ids must be unique and match size")
        return self

    def resolved_ids(self) -> list[str]:
        return self.agent_ids or [f"agent_{i}" for i in range(self.size)]


class SocialSimulationConfig(Cfg):
    ticks: int = 20
    seed: int = 42
    activation_order: Literal["configured", "shuffled"] = "configured"


class InitialPostConfig(Cfg):
    agent_id: str
    content: str = Field(min_length=1)


class SocialV2Config(Cfg):
    experiment_id: str = "social_v2_baseline"
    environment: SocialEnvironmentConfig = Field(default_factory=SocialEnvironmentConfig)
    population: PopulationConfig = Field(default_factory=PopulationConfig)
    cognitive_architecture: CognitiveArchitectureConfig = Field(
        default_factory=CognitiveArchitectureConfig
    )
    cognitive_processing: ProcessingConfig = Field(default_factory=ProcessingConfig)
    cognitive_goals: GoalConfig = Field(default_factory=GoalConfig)
    cognitive_initial_states: dict[str, AgentCognitiveInitialConfig] = Field(default_factory=dict)
    cognitive_benchmark: BenchmarkConfig = Field(default_factory=BenchmarkConfig)
    social_actions: SocialActionsConfig = Field(default_factory=SocialActionsConfig)
    social_topology: SocialTopologyConfig = Field(default_factory=SocialTopologyConfig)
    feed: FeedConfig = Field(default_factory=FeedConfig)
    simulation: SocialSimulationConfig = Field(default_factory=SocialSimulationConfig)
    topic: str = "The university is considering extending library opening hours."
    initial_posts: list[InitialPostConfig] = Field(default_factory=list)

    @model_validator(mode="after")
    def cognitive_consistency(self):
        known = set(self.population.resolved_ids())
        if set(self.cognitive_initial_states) - known or set(self.population.profiles) - known:
            raise ValueError("initial states and profiles must refer to configured agents")
        if self.population.size < 1 or self.simulation.ticks < 1 or self.feed.max_items < 1:
            raise ValueError("population, ticks and feed size must be positive")
        if self.cognitive_architecture.enabled:
            if not self.topic.strip():
                raise ValueError("cognitive experiments require a nonempty initial topic")
            if not self.social_actions.no_op:
                raise ValueError("cognitive experiments require no_op for blocked decisions")
            if any("no_op" in c.forbidden_actions for c in self.cognitive_initial_states.values()):
                raise ValueError("per-agent constraints must allow no_op fallback")
        if any(p.agent_id not in known for p in self.initial_posts):
            raise ValueError("initial post authors must be configured agents")
        if self.initial_posts and not self.social_actions.create_post:
            raise ValueError("initial posts require create_post to be enabled")
        if not self.social_topology.dynamic and (
            self.social_actions.follow or self.social_actions.unfollow
        ):
            raise ValueError("follow/unfollow require social_topology.dynamic=true")
        return self


def load_social_v2_config(path: str | Path) -> SocialV2Config:
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    return SocialV2Config.model_validate(data)
