"""Behavioral invariants and integration tests for the cognitive extension."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from core.cognitive_config import CognitiveArchitectureConfig, GoalConfig, ProcessingConfig
from core.cognitive_schemas import CognitiveState, Goal, GoalStep, MemoryItem
from core.social_config import SocialV2Config, load_social_v2_config
from core.social_schemas import (
    ActionValidation,
    CreatePostAction,
    FeedItem,
    NoOpAction,
    PostCreatedEvent,
    ReplyAction,
    ReplyCreatedEvent,
    SocialActionResult,
    SocialPerception,
)
from modules.cognition.architecture import build_architectures
from modules.cognition.context import DecisionContext
from modules.cognition.goals import GoalProgressTracker
from modules.cognition.policy import CognitivePolicy
from modules.cognition.selector import ArchitectureSelector
from modules.evaluation.cognitive_metrics import evaluate_cognition
from modules.memory.screening import MemoryScreener
from modules.memory.social_memory import SocialFifoMemory
from modules.perception.attention import ObservationAttention
from modules.planning.cognitive_decision import RuleBasedDecisionComponents
from social.benchmark import holm_adjust, paired_sign_test, run_comparison
from social.controller import SocialExperimentController


def config(**extra) -> SocialV2Config:
    data = {
        "experiment_id": "test_cognition",
        "topic": "library hours",
        "environment": {"backend": "in_memory"},
        "population": {"size": 3, "agent_ids": ["a", "b", "c"]},
        "social_topology": {"following": {"a": ["b", "c"], "b": ["a", "c"], "c": ["a", "b"]}},
        "simulation": {"ticks": 8, "seed": 17, "activation_order": "shuffled"},
        "cognitive_architecture": {"enabled": True},
    }
    return SocialV2Config.model_validate(data | extra)


def perception(tick=0, posts=()) -> SocialPerception:
    return SocialPerception(
        agent_id="a", tick=tick, topic_context="library hours", feed_items=list(posts)
    )


def post(pid="p1", content="I support longer library hours") -> FeedItem:
    return FeedItem(post_id=pid, author_id="b", content=content, created_tick=0)


def context(
    *, uncertainty=0.2, steps=2, architecture=None, dwell=0, load=2, failures=0
) -> DecisionContext:
    goal = Goal(
        goal_id="g1",
        kind="exchange_views",
        description="Respond to distinct posts",
        topic="library hours",
        created_tick=0,
        max_steps=4,
        plan=tuple(
            GoalStep(step_id=str(i), description="Respond", action_types=("reply",))
            for i in range(steps)
        ),
    )
    state = CognitiveState(
        agent_id="a",
        topic="library hours",
        uncertainty=uncertainty,
        current_goal=goal,
        architecture=architecture,
        architecture_dwell=dwell,
        consecutive_failures=failures,
    )
    p = perception(posts=[post(f"p{i}") for i in range(load)])
    return DecisionContext(
        agent_id="a",
        tick=0,
        topic=p.topic_context,
        perception=p,
        attended=tuple(p.feed_items),
        memories=(),
        state=state,
        allowed_actions=("create_post", "reply", "like_post", "no_op"),
    )


@pytest.mark.parametrize("name", ["pipeline", "parallel", "feedback", "hierarchical"])
def test_fixed_architecture_is_used_throughout_a_real_run(name, tmp_path):
    cfg = config(cognitive_architecture={"enabled": True, "mode": "fixed", "type": name})
    out = SocialExperimentController(cfg, tmp_path).run()
    traces = [json.loads(line) for line in (out / "cognitive_trace.jsonl").read_text().splitlines()]
    assert len(traces) == 24 and {t["architecture"] for t in traces} == {name}
    assert all(t["executed_success"] for t in traces)
    assert all(t["goal_attempts"] <= t["goal_max_steps"] for t in traces)
    assert any(t["goal_completed"] for t in traces)
    assert all(not t["architecture_switched"] for t in traces)


def test_dynamic_switches_preserve_the_active_goal(tmp_path):
    cfg = load_social_v2_config("configs/social_cognitive_dynamic.yaml")
    out = SocialExperimentController(cfg, tmp_path).run()
    rows = [json.loads(line) for line in (out / "cognitive_trace.jsonl").read_text().splitlines()]
    assert any(t["architecture_switched"] for t in rows)
    previous = {}
    found = False
    for row in rows:
        before = previous.get(row["agent_id"])
        if before and row["architecture_switched"] and before["goal_status"] == "active":
            assert row["goal_id"] == before["goal_id"]
            assert row["goal_attempts"] == before["goal_attempts"] + 1
            found = True
        previous[row["agent_id"]] = row
    assert found


@pytest.mark.parametrize(
    "kwargs,expected",
    [
        ({"failures": 1}, "feedback"),
        ({"load": 10}, "parallel"),
        ({"uncertainty": 0.9}, "feedback"),
        ({"steps": 2}, "hierarchical"),
        ({"steps": 1}, "pipeline"),
    ],
)
def test_dynamic_rules_and_signal_precedence(kwargs, expected):
    selector = ArchitectureSelector(CognitiveArchitectureConfig(mode="dynamic"))
    assert selector.select(context(**kwargs)).architecture == expected


def test_dynamic_dwell_guard_is_per_agent():
    selector = ArchitectureSelector(CognitiveArchitectureConfig(mode="dynamic", min_dwell_steps=3))
    guarded = selector.select(context(architecture="pipeline", dwell=1, failures=1))
    assert guarded.architecture == "pipeline" and guarded.reason == "minimum_dwell_guard"
    assert (
        selector.select(context(architecture="pipeline", dwell=3, failures=1)).architecture
        == "feedback"
    )


def test_disallowed_architecture_has_explicit_fallback():
    selector = ArchitectureSelector(
        CognitiveArchitectureConfig(mode="dynamic", allowed=("pipeline",))
    )
    result = selector.select(context(failures=1))
    assert result.architecture == "pipeline" and result.reason == "desired_architecture_unavailable"


def test_goal_only_advances_after_matching_execution_events():
    policy = CognitivePolicy(config(), RuleBasedDecisionComponents())
    action, _ = policy.propose("a", perception(), [], 0)
    state = policy.states.get("a")
    assert state.current_goal.attempts == 0 and state.current_goal.progress == 0
    empty_result = SocialActionResult(
        tick=0, action=action, success=True, validation=ActionValidation(accepted=True)
    )
    final = policy.observe_result(empty_result)
    assert not final.goal_completed and not final.goal_advanced
    assert policy.states.get("a").current_goal.attempts == 1


def test_success_completes_goal_and_next_goal_is_generated_next_decision():
    policy = CognitivePolicy(config(), RuleBasedDecisionComponents())
    action, _ = policy.propose("a", perception(), [], 0)
    event = PostCreatedEvent(
        event_id="e1", tick=0, agent_id="a", post_id="own1", content=action.content
    )
    final = policy.observe_result(
        SocialActionResult(
            tick=0,
            action=action,
            success=True,
            validation=ActionValidation(accepted=True),
            events=[event],
        )
    )
    assert final.goal_completed and policy.states.get("a").current_goal.status == "completed"
    _, next_trace = policy.propose("a", perception(1, [post()]), [], 1)
    assert next_trace.goal_id != final.goal_id and next_trace.goal_generated
    assert next_trace.goal_kind == "exchange_views"


def test_failed_action_consumes_budget_without_advancing():
    cfg = config(cognitive_goals={"max_steps_per_goal": 1})
    policy = CognitivePolicy(cfg, RuleBasedDecisionComponents())
    action, _ = policy.propose("a", perception(), [], 0)
    result = policy.observe_result(
        SocialActionResult(
            tick=0,
            action=action,
            success=False,
            validation=ActionValidation(accepted=False, reason="test_failure"),
        )
    )
    assert result.goal_expired and not result.goal_advanced
    assert policy.states.get("a").consecutive_failures == 1


def test_noop_only_goals_expire_and_are_replaced(tmp_path):
    cfg = load_social_v2_config("configs/social_cognitive_blocked.yaml")
    out = SocialExperimentController(cfg, tmp_path).run()
    metrics = json.loads((out / "cognitive_evaluation.json").read_text())
    assert metrics["goals_completed"] == 0 and metrics["goals_expired"] == 2
    assert metrics["goals_started"] == 3 and metrics["goals_active_at_end"] == 1
    assert metrics["goal_budget_violations"] == 0


def test_duplicate_result_cannot_advance_twice():
    policy = CognitivePolicy(config(), RuleBasedDecisionComponents())
    action, _ = policy.propose("a", perception(), [], 0)
    result = SocialActionResult(
        tick=0,
        action=action,
        success=False,
        validation=ActionValidation(accepted=False, reason="failure"),
    )
    policy.observe_result(result)
    with pytest.raises(ValueError, match="pending"):
        policy.observe_result(result)
    assert policy.states.get("a").decision_count == 1


def test_pending_proposal_is_idempotent_and_must_be_reconciled():
    policy = CognitivePolicy(config(), RuleBasedDecisionComponents())
    first = policy.propose("a", perception(), [], 0)
    assert policy.propose("a", perception(), [], 0) == first
    with pytest.raises(RuntimeError, match="reconciled"):
        policy.propose("a", perception(1), [], 1)


def test_mismatched_actor_tick_and_result_are_rejected():
    policy = CognitivePolicy(config(), RuleBasedDecisionComponents())
    with pytest.raises(ValueError):
        policy.propose("b", perception(), [], 0)
    action, _ = policy.propose("a", perception(), [], 0)
    with pytest.raises(ValueError, match="pending"):
        policy.observe_result(
            SocialActionResult(
                tick=1, action=action, success=True, validation=ActionValidation(accepted=True)
            )
        )


def test_state_snapshots_are_isolated_and_agent_specific():
    policy = CognitivePolicy(
        config(
            population={
                "size": 3,
                "agent_ids": ["a", "b", "c"],
                "profiles": {"a": {"role": "student"}},
            }
        ),
        RuleBasedDecisionComponents(),
    )
    snapshot = policy.states.get("a")
    snapshot.profile["role"] = "mutated"
    assert policy.states.get("a").profile["role"] == "student"
    policy.propose("a", perception(), [], 0)
    assert policy.states.get("b").current_goal is None


def test_attention_preserves_visibility_and_prioritizes_topic():
    p = perception(posts=[post("irrelevant", "Football match"), post("relevant", "library hours")])
    state = CognitiveState(agent_id="a", topic="library hours")
    selected, _ = ObservationAttention(1).select(p, state)
    assert [x.post_id for x in selected] == ["relevant"]
    assert len(p.feed_items) == 2


def test_persian_attention_matches_unicode_words():
    p = perception(
        posts=[post("other", "نتیجه مسابقه فوتبال"), post("related", "ساعت کتابخانه افزایش یابد")]
    )
    state = CognitiveState(agent_id="a", topic="ساعت کتابخانه")
    selected, _ = ObservationAttention(1).select(p, state)
    assert selected[0].post_id == "related"


def test_memory_screening_rejects_cross_agent_and_future_data():
    screen = MemoryScreener(2)
    state = CognitiveState(agent_id="a", topic="library")
    with pytest.raises(ValueError, match="cross-agent"):
        screen.select(
            "a", [MemoryItem(memory_id="m1", agent_id="b", tick=0, text="secret")], state, (), 0
        )
    with pytest.raises(ValueError, match="future"):
        screen.select(
            "a", [MemoryItem(memory_id="m2", agent_id="a", tick=3, text="future")], state, (), 0
        )


def test_memory_screening_is_bounded_deduplicated_and_non_destructive():
    memories = [
        MemoryItem(memory_id=f"m{i}", agent_id="a", tick=i, text="library hours") for i in range(8)
    ]
    selected = MemoryScreener(2).select(
        "a", memories + [memories[0]], CognitiveState(agent_id="a", topic="library"), (), 9
    )
    assert len(selected) == 2 and len({m.memory_id for m in selected}) == 2
    assert len(memories) == 8


def test_beliefs_are_attributed_not_shared_and_keep_conflicting_claims():
    policy = CognitivePolicy(config(), RuleBasedDecisionComponents())
    policy.propose(
        "a",
        perception(
            posts=[post("yes", "I support library hours"), post("no", "I oppose library hours")]
        ),
        [],
        0,
    )
    state = policy.states.get("a")
    assert {b.source_id for b in state.beliefs} == {"yes", "no"}
    assert all(b.author_id == "b" and b.confidence < 1 for b in state.beliefs)
    assert state.uncertainty > 0.7 and not policy.states.get("b").beliefs


def test_reference_components_do_not_propose_repeated_likes(tmp_path):
    actions = {
        "create_post": True,
        "reply": False,
        "like": True,
        "repost": False,
        "quote_post": False,
    }
    cfg = config(social_actions=actions)
    out = SocialExperimentController(cfg, tmp_path).run()
    metrics = json.loads((out / "cognitive_evaluation.json").read_text())
    assert metrics["repeated_interactions"] == 0


def test_plan_does_not_advance_on_a_repeated_target():
    ctx = context()
    tracker = GoalProgressTracker(GoalConfig())
    action = ReplyAction(agent_id="a", target_post_id="p0", content="x")
    event = ReplyCreatedEvent(
        event_id="e", agent_id="a", tick=0, post_id="reply1", target_post_id="p0", content="x"
    )
    result = SocialActionResult(
        tick=0,
        action=action,
        success=True,
        validation=ActionValidation(accepted=True),
        events=[event],
    )
    state, advanced = tracker.reconcile(ctx.state, result)
    assert advanced and state.current_goal.progress == 0.5
    from core.cognitive_schemas import ExecutedDecision

    state = state.model_copy(
        update={
            "action_history": (
                ExecutedDecision(tick=0, action_type="reply", target_post_id="p0", success=True),
            )
        }
    )
    state, advanced = tracker.reconcile(state, result.model_copy(update={"tick": 1}))
    assert not advanced and state.current_goal.progress == 0.5


def test_shared_components_can_be_replaced_in_all_architectures():
    backend = RuleBasedDecisionComponents()
    ctx = context()
    original = ctx.model_dump()
    for architecture in build_architectures(
        ProcessingConfig(), CognitiveArchitectureConfig()
    ).values():
        result = architecture.run(ctx, backend)
        assert result.action.agent_id == "a" and result.action.action_type == "reply"
        assert ctx.model_dump() == original


def test_feedback_and_hierarchy_enforce_step_when_relevance_alone_conflicts():
    ctx = context(load=1)
    irrelevant = post("irrelevant", "football game")
    ctx = ctx.model_copy(update={"attended": (irrelevant,)})
    arches = build_architectures(
        ProcessingConfig(goal_weight=0, relevance_weight=1, social_weight=0),
        CognitiveArchitectureConfig(),
    )
    backend = RuleBasedDecisionComponents()
    assert arches["pipeline"].run(ctx, backend).action.action_type == "create_post"
    feedback = arches["feedback"].run(ctx, backend)
    assert feedback.action.action_type == "reply" and feedback.feedback_passes == 2
    assert "goal_step_mismatch" in feedback.review_issues
    assert arches["hierarchical"].run(ctx, backend).action.action_type == "reply"


def test_parallel_records_branch_disagreement_without_calling_it_an_error():
    output = build_architectures(ProcessingConfig(), CognitiveArchitectureConfig())["parallel"].run(
        context(), RuleBasedDecisionComponents()
    )
    assert set(output.branch_choices) == {"goal", "relevance", "social"}
    assert isinstance(output.branch_conflict, bool)


def test_component_contract_rejects_invalid_scores():
    class Broken(RuleBasedDecisionComponents):
        def score_options(self, context, options, dimension):
            return {o.option_id: float("nan") for o in options}

    architecture = build_architectures(ProcessingConfig(), CognitiveArchitectureConfig())[
        "pipeline"
    ]
    with pytest.raises(ValueError, match="finite"):
        architecture.run(context(), Broken())


def test_engine_observation_barrier_and_phase_order(tmp_path):
    out = SocialExperimentController(config(), tmp_path).run()
    rows = [json.loads(x) for x in (out / "cognitive_trace.jsonl").read_text().splitlines()]
    assert all(not row["available_feed_item_ids"] for row in rows if row["tick"] == 0)
    ticks = [json.loads(x) for x in (out / "tick_metrics.jsonl").read_text().splitlines()]
    assert all(len(row["phases"]) == 9 for row in ticks)
    assert ticks[0]["phases"][2] == "propose_actions"
    assert ticks[0]["phases"][4] == "execute_actions"
    assert all(row["cognition_cumulative"]["goals_active_at_end"] >= 0 for row in ticks)
    assert ticks[-1]["cognition_cumulative"]["decisions"] == 24


def test_repeated_runs_do_not_overwrite_and_same_seed_reproduces_events(tmp_path):
    ctl = SocialExperimentController(config(), tmp_path)
    a, b = ctl.run(), ctl.run()
    assert (
        a != b
        and (a / "social_events.jsonl").read_bytes() == (b / "social_events.jsonl").read_bytes()
    )
    assert (a / "cognitive_snapshot.json").read_bytes() == (
        b / "cognitive_snapshot.json"
    ).read_bytes()


def test_seed_changes_execution_order(tmp_path):
    first = config()
    data = first.model_dump()
    data["simulation"]["seed"] = 99
    a = SocialExperimentController(first, tmp_path).run()
    b = SocialExperimentController(SocialV2Config.model_validate(data), tmp_path).run()
    orders = lambda p: [
        json.loads(x)["execution_order"]
        for x in (p / "tick_metrics.jsonl").read_text().splitlines()
    ]
    assert orders(a) != orders(b)


def test_generation_log_is_pre_execution_and_completion_has_evidence(tmp_path):
    out = SocialExperimentController(config(), tmp_path).run()
    events = [json.loads(x) for x in (out / "goal_events.jsonl").read_text().splitlines()]
    assert all(
        x["goal"]["attempts"] == 0 and x["goal"]["status"] == "active"
        for x in events
        if x["event"] == "generated"
    )
    for item in events:
        if item["event"] == "completed":
            assert all(step["evidence_ids"] for step in item["goal"]["plan"])


def test_initial_profiles_and_posts_are_used_without_inventing_agents(tmp_path):
    cfg = config(initial_posts=[{"agent_id": "b", "content": "I support library hours"}])
    out = SocialExperimentController(cfg, tmp_path).run()
    rows = [json.loads(x) for x in (out / "cognitive_trace.jsonl").read_text().splitlines()]
    assert next(x for x in rows if x["agent_id"] == "a")["goal_kind"] == "exchange_views"
    assert json.loads((out / "social_snapshot.json").read_text())["agent_ids"] == ["a", "b", "c"]


def test_legacy_string_memory_remains_accepted():
    policy = CognitivePolicy(config(), RuleBasedDecisionComponents())
    _, trace = policy.propose("a", perception(), ["library hours were discussed"], 0)
    assert trace.selected_memory_ids == ["a:legacy:0"]


def test_structured_memory_does_not_leak_other_agents_records():
    memory = SocialFifoMemory()
    action = NoOpAction(agent_id="a")
    result = SocialActionResult(
        tick=0, action=action, success=True, validation=ActionValidation(accepted=True)
    )
    memory.store("a", perception(posts=[post()]), action, result, 0)
    assert memory.retrieve_records("a", perception(1), 1)
    assert not memory.retrieve_records("b", SocialPerception(agent_id="b", tick=1), 1)


@pytest.mark.parametrize(
    "extra",
    [
        {"cognitive_architecture": {"enabled": True, "allowed": []}},
        {"cognitive_architecture": {"type": "unknown"}},
        {"cognitive_goals": {"max_steps_per_goal": 0}},
        {"cognitive_initial_states": {"unknown": {}}},
        {"cognitive_initial_states": {"a": {"forbidden_actions": ["no_op"]}}},
        {"topic": "  "},
        {"cognitive_processing": {"goal_weight": 0, "relevance_weight": 0, "social_weight": 0}},
    ],
)
def test_invalid_experiment_configs_fail_before_execution(extra):
    with pytest.raises(ValidationError):
        config(**extra)


def test_metrics_report_missing_semantic_labels_and_empty_samples_honestly():
    metrics = evaluate_cognition([])
    assert metrics["goal_completion_rate_started"] is None
    assert metrics["semantic_decision_quality"]["value"] is None
    assert metrics["mean_latency_ms"] is None


def test_sign_test_ties_and_holm_known_results():
    assert paired_sign_test([1] * 6, [0] * 6)["p_two_sided"] == pytest.approx(0.03125)
    assert paired_sign_test([1, 1], [1, 1])["p_two_sided"] == 1
    assert holm_adjust([0.01, 0.04, 0.03]) == pytest.approx([0.03, 0.06, 0.06])


def test_paired_benchmark_runs_every_seed_and_mode(tmp_path):
    cfg = config(
        cognitive_benchmark={"seeds": [11, 23], "modes": ["pipeline", "hierarchical", "dynamic"]}
    )
    output = run_comparison(cfg, tmp_path / "comparison")
    report = json.loads((output / "comparison.json").read_text())
    assert set(report["summary"]) == {"pipeline", "hierarchical", "dynamic"}
    assert len(report["paired_tests"]) == 2
    assert all(t["n_pairs"] == 2 and "p_holm" in t for t in report["paired_tests"])
    assert len((output / "paired_runs.csv").read_text().splitlines()) == 7


def test_cognition_and_architectures_cannot_import_environment_or_evaluation():
    import ast

    for path in Path("src/modules/cognition").rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text())):
            if isinstance(node, ast.ImportFrom) and node.module:
                assert not node.module.startswith(("environments", "modules.evaluation"))


def test_central_constraints_are_enforced_even_with_an_incomplete_plugin_review():
    class IncompleteReviewer(RuleBasedDecisionComponents):
        def generate_options(self, ctx):
            from core.cognitive_schemas import ActionOption

            return (
                ActionOption(
                    option_id="forbidden",
                    action=CreatePostAction(agent_id=ctx.agent_id, content="x"),
                ),
            )

        def review_action(self, context, action):
            return ()

    cfg = config(cognitive_initial_states={"a": {"forbidden_actions": ["create_post"]}})
    action, trace = CognitivePolicy(cfg, IncompleteReviewer()).propose("a", perception(), [], 0)
    assert action.action_type == "no_op" and "action_forbidden" in trace.coordination_issues


def test_per_goal_kind_budget_and_agent_override():
    cfg = config(
        cognitive_goals={"max_steps_per_goal": 4, "step_budgets": {"start_discussion": 2}},
        cognitive_initial_states={"b": {"max_goal_steps": 3}},
    )
    policy = CognitivePolicy(cfg, RuleBasedDecisionComponents())
    _, a = policy.propose("a", perception(), [], 0)
    _, b = policy.propose("b", SocialPerception(agent_id="b", tick=0), [], 0)
    assert a.goal_max_steps == 2 and b.goal_max_steps == 3


def test_frozen_context_evaluation_and_missing_labels(tmp_path):
    from modules.evaluation.cognitive_probes import evaluate_probes

    output = evaluate_probes(
        config(),
        "data/cognitive_decision_probes.jsonl",
        tmp_path / "labeled",
        RuleBasedDecisionComponents(),
    )
    report = json.loads((output / "probe_evaluation.json").read_text())
    assert len(report["summary"]) == 4
    assert all(m["probes"] == 4 and m["labeled_probes"] == 4 for m in report["summary"].values())
    run = SocialExperimentController(config(), tmp_path / "online").run()
    output = evaluate_probes(
        config(),
        run / "decision_contexts.jsonl",
        tmp_path / "unlabeled",
        RuleBasedDecisionComponents(),
    )
    report = json.loads((output / "probe_evaluation.json").read_text())
    assert all(m["reference_action_agreement"] is None for m in report["summary"].values())


def test_replayed_or_wrong_target_event_cannot_complete_a_goal():
    ctx = context(steps=1)
    action = ReplyAction(agent_id="a", target_post_id="p0", content="x")
    event = ReplyCreatedEvent(
        event_id="e", agent_id="a", tick=0, post_id="new", target_post_id="wrong", content="x"
    )
    result = SocialActionResult(
        tick=0,
        action=action,
        success=True,
        validation=ActionValidation(accepted=True),
        events=[event],
    )
    state, advanced = GoalProgressTracker(GoalConfig()).reconcile(ctx.state, result)
    assert not advanced and state.current_goal.status == "active"
