"""Event lifecycle state machine.

Defines valid status transitions and provides helpers for validating
and executing status changes on Event instances.

Lifecycle::

    ┌────────┐     ┌────────┐     ┌───────────┐     ┌──────────┐
    │ draft  │────▶│ active │────▶│ completed │────▶│ archived │
    └────────┘     └────────┘     └───────────┘     └──────────┘
         │              │
         ▼              ▼
    ┌──────────┐  ┌───────────┐
    │cancelled │  │ cancelled │
    └──────────┘  └───────────┘

* ``archived`` and ``cancelled`` are terminal — no further transitions.
* ``completed`` → ``archived`` is the normal post-event flow.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from interface.events.models import Event


# Valid transitions: {from_status: set[allowed_to_statuses]}
VALID_TRANSITIONS: dict[str, set[str]] = {
    "draft": {"active", "cancelled"},
    "active": {"completed", "cancelled"},
    "completed": {"archived"},
    "archived": set(),  # terminal
    "cancelled": set(),  # terminal
}


def get_valid_transitions(current_status: str) -> set[str]:
    """Return the set of statuses that ``current_status`` can transition to."""
    return VALID_TRANSITIONS.get(current_status, set()).copy()


def can_transition(current_status: str, target_status: str) -> bool:
    """Return ``True`` if the transition from *current* → *target* is valid."""
    return target_status in VALID_TRANSITIONS.get(current_status, set())


def transition_event(event: Event, target_status: str) -> str | None:
    """Attempt a status transition on an Event instance.

    Returns ``None`` on success (the event's ``status`` is updated in-place),
    or an error message string explaining why the transition is invalid.
    """
    current = event.status
    if current == target_status:
        return None  # already in the desired state
    if can_transition(current, target_status):
        event.status = target_status
        return None
    allowed = sorted(VALID_TRANSITIONS.get(current, set()))
    if not allowed:
        return f"Event is in a terminal status ({current}) and cannot be changed."
    return (
        f"Cannot transition from '{current}' to '{target_status}'. "
        f"Allowed transitions: {', '.join(allowed)}."
    )
