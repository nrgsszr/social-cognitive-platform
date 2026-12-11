"""Reference Student-2 decision components. Architectures only orchestrate these."""

from __future__ import annotations

from core.cognitive_schemas import ActionOption
from core.social_schemas import (
    CreatePostAction,
    LikePostAction,
    NoOpAction,
    QuotePostAction,
    ReplyAction,
    RepostAction,
    SocialAction,
)
from modules.cognition.context import DecisionContext
from modules.cognition.contracts import ScoreDimension
from modules.perception.attention import relevance


class RuleBasedDecisionComponents:
    """Pure, deterministic reference logic; replace via DecisionComponents protocol."""

    def generate_options(self, context: DecisionContext) -> tuple[ActionOption, ...]:
        allowed = set(context.allowed_actions)
        options: list[ActionOption] = []
        stance = (
            "support"
            if context.state.stance > 0.15
            else ("oppose" if context.state.stance < -0.15 else "am considering")
        )
        role = context.state.profile.get("role", "participant")
        if "create_post" in allowed:
            action = CreatePostAction(
                agent_id=context.agent_id,
                content=f"As a {role}, I {stance} the proposal about {context.topic}. "
                f"My contribution #{context.state.goal_counter}: let us compare benefits and concerns.",
            )
            options.append(ActionOption(option_id="create_post", action=action))
        for post in context.attended:
            factories = {
                "reply": lambda post=post: ReplyAction(
                    agent_id=context.agent_id,
                    target_post_id=post.post_id,
                    content=f"On {context.topic}, I {stance} this proposal. "
                    f"@{post.author_id}, which practical consequences should we examine?",
                ),
                "like_post": lambda post=post: LikePostAction(
                    agent_id=context.agent_id, target_post_id=post.post_id
                ),
                "repost": lambda post=post: RepostAction(
                    agent_id=context.agent_id, target_post_id=post.post_id
                ),
                "quote_post": lambda post=post: QuotePostAction(
                    agent_id=context.agent_id,
                    target_post_id=post.post_id,
                    content=f"Sharing @{post.author_id}'s contribution about {context.topic}; "
                    f"I {stance} the proposal and invite other perspectives.",
                ),
            }
            for kind, factory in factories.items():
                if kind in allowed and not context.was_executed(kind, post.post_id):
                    options.append(
                        ActionOption(
                            option_id=f"{kind}:{post.post_id}",
                            action=factory(),
                            target_post_id=post.post_id,
                        )
                    )
        if "no_op" in allowed:
            options.append(
                ActionOption(option_id="no_op", action=NoOpAction(agent_id=context.agent_id))
            )
        return tuple(options)

    def score_options(
        self, context: DecisionContext, options: tuple[ActionOption, ...], dimension: ScoreDimension
    ) -> dict[str, float]:
        posts = {post.post_id: post for post in context.attended}
        scores: dict[str, float] = {}
        for option in options:
            post = posts.get(option.target_post_id or "")
            kind = option.action.action_type
            if dimension == "goal":
                score = float(kind in context.required_actions)
            elif dimension == "relevance":
                score = (
                    relevance(post.content, context.topic, context.state.interests)
                    if post
                    else (0.5 if kind == "create_post" else 0.0)
                )
            else:
                score = min(1.0, (1 + post.like_count + post.reply_count) / 10) if post else 0.0
                if kind == "reply":
                    score = min(1.0, score + 0.2)
            scores[option.option_id] = score
        return scores

    def select_option(
        self, options: tuple[ActionOption, ...], scores: dict[str, float]
    ) -> ActionOption:
        if not options:
            raise ValueError("decision component received an empty option set")
        return min(options, key=lambda option: (-scores[option.option_id], option.option_id))

    def review_action(self, context: DecisionContext, action: SocialAction) -> tuple[str, ...]:
        issues: list[str] = []
        if action.agent_id != context.agent_id:
            issues.append("actor_mismatch")
        if action.action_type not in context.allowed_actions:
            issues.append("action_forbidden")
        target = getattr(action, "target_post_id", None)
        if target is not None:
            if target not in {p.post_id for p in context.attended}:
                issues.append("target_outside_attention")
            if context.was_executed(action.action_type, target):
                issues.append("repeated_interaction")
        if action.action_type != "no_op" and action.action_type not in context.required_actions:
            issues.append("goal_step_mismatch")
        return tuple(issues)
