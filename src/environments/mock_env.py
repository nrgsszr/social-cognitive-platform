"""Default mock environment — grid-backed (ARCHITECTURE.md §5.9)."""

from __future__ import annotations

from environments.adapters.grid_adapter import GridWorldAdapter


class MockEnvironment(GridWorldAdapter):
    """Mock world used as the default experiment environment.

    Behavior (CONTRACTS.md §18): arrival events at init, social announcements on
    successful speaks, and a ``tick_notification`` on every ``step_world``.
    All of that is implemented by ``GridWorldAdapter``; this class is the
    composition-facing name for the default mock.
    """


__all__ = ["MockEnvironment"]
