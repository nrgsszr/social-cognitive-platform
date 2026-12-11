"""Shared adapter helpers (not part of the public EnvironmentAdapter port)."""

from __future__ import annotations

from core.schemas import (
    ActionProposal,
    ActionResult,
    ExecutedAction,
    FailureReason,
    MoveAction,
    PendingExecution,
    SpeakAction,
    ValidationDecision,
    WaitAction,
)


def accept() -> ValidationDecision:
    return ValidationDecision(accepted=True)


def reject(
    reason: FailureReason,
    *,
    detail: str | None = None,
) -> ValidationDecision:
    return ValidationDecision(accepted=False, failure_reason=reason, detail=detail)


def failure_result(
    pending: PendingExecution,
    tick: int,
    reason: FailureReason,
    *,
    detail: str | None = None,
) -> ActionResult:
    action = pending.proposed_action
    return ActionResult(
        agent_id=action.agent_id,
        tick=tick,
        proposed_action=action,
        executed_action=None,
        action_origin=pending.action_origin,
        success=False,
        failure_reason=reason,
        detail=detail,
    )


def success_result(
    pending: PendingExecution,
    tick: int,
    executed: ExecutedAction,
    *,
    detail: str | None = None,
) -> ActionResult:
    action = pending.proposed_action
    failure_reason: FailureReason | None = None
    if pending.action_origin == "fallback":
        failure_reason = pending.planning_failure_reason
    return ActionResult(
        agent_id=action.agent_id,
        tick=tick,
        proposed_action=action,
        executed_action=executed,
        action_origin=pending.action_origin,
        success=True,
        failure_reason=failure_reason,
        detail=detail,
    )


def executed_from_proposal(
    action: ActionProposal,
    *,
    resolved_position: tuple[int, int] | None = None,
) -> ExecutedAction:
    if isinstance(action, MoveAction):
        target = action.target_position
        resolved = resolved_position if resolved_position is not None else target
        return ExecutedAction(
            agent_id=action.agent_id,
            action_type="move",
            target_position=target,
            resolved_position=resolved,
        )
    if isinstance(action, SpeakAction):
        return ExecutedAction(
            agent_id=action.agent_id,
            action_type="speak",
            content=action.content,
            target_agent_id=action.target_agent_id,
        )
    if isinstance(action, WaitAction):
        return ExecutedAction(agent_id=action.agent_id, action_type="wait")
    raise TypeError(f"unsupported action type: {type(action)!r}")
