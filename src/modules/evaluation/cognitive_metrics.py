"""Audit metrics from executed traces. Semantic quality is not inferred from action counts."""

from __future__ import annotations

from collections import Counter

from core.social_schemas import CognitiveTrace


def evaluate_cognition(traces: list[CognitiveTrace]) -> dict:
    total = len(traces)
    generated = sum(t.goal_generated for t in traces)
    completed = sum(t.goal_completed for t in traces)
    expired = sum(t.goal_expired for t in traces)
    closed = completed + expired
    latest_by_agent = {trace.agent_id: trace for trace in traces}
    completed_steps = [t.goal_attempts for t in traces if t.goal_completed]
    per_agent = {}
    for aid in sorted({t.agent_id for t in traces}):
        rows = [t for t in traces if t.agent_id == aid]
        per_agent[aid] = {
            "decisions": len(rows),
            "goals_started": sum(t.goal_generated for t in rows),
            "goals_completed": sum(t.goal_completed for t in rows),
            "goals_expired": sum(t.goal_expired for t in rows),
            "architecture_switches": sum(t.architecture_switched for t in rows),
        }
    issues = sum(bool(t.coordination_issues) for t in traces)
    repetition = Counter(
        (t.agent_id, t.proposed_action_type, t.target_post_id)
        for t in traces
        if t.executed_success and t.target_post_id
    )
    repeats = sum(max(0, count - 1) for count in repetition.values())
    return {
        "metric_version": "cognitive-v1",
        "decisions": total,
        "goals_started": generated,
        "goals_completed": completed,
        "goals_expired": expired,
        "goals_active_at_end": sum(t.goal_status == "active" for t in latest_by_agent.values()),
        "goal_completion_rate_closed": completed / closed if closed else None,
        "goal_completion_rate_started": completed / generated if generated else None,
        "mean_decisions_per_completed_goal": sum(completed_steps) / len(completed_steps)
        if completed_steps
        else None,
        "execution_validity_rate": sum(t.executed_success is True for t in traces) / total
        if total
        else None,
        "goal_step_alignment_rate": sum(t.goal_advanced for t in traces) / total if total else None,
        "coordination_error_rate": issues / total if total else None,
        "repeated_interactions": repeats,
        "architecture_switch_count": sum(t.architecture_switched for t in traces),
        "architecture_usage": dict(sorted(Counter(t.architecture for t in traces).items())),
        "parallel_branch_conflict_count": sum(t.branch_conflict for t in traces),
        "feedback_review_count": sum(t.feedback_passes for t in traces),
        "component_call_count": sum(t.component_calls for t in traces),
        "mean_latency_ms": sum(t.latency_ms for t in traces) / total if total else None,
        "llm_call_count": sum(t.llm_call_count for t in traces),
        "token_usage": sum(t.prompt_tokens + t.completion_tokens for t in traces),
        "goal_budget_violations": sum(t.goal_attempts > t.goal_max_steps for t in traces),
        "per_agent": per_agent,
        "semantic_decision_quality": {
            "value": None,
            "status": "requires_independent_labels_or_human_ratings",
        },
        "semantic_behavioral_coherence": {
            "value": None,
            "status": "requires_independent_sequence_ratings",
        },
        "interpretation": "Operational goal success means verified social events, not persuasion, truth or welfare.",
    }
