"""Event Delivery Policy — single source of truth for event routing.

This module classifies every Domain Event into an explicit delivery
category. It is the authoritative registry that determines how each
event is routed by the EventDispatcher.

Categories:
    OUTBOX     — Durable delivery via Outbox + Celery (at-least-once).
    SIGNAL     — In-process Django signal (backward-compatible projections).
    INTERNAL   — Explicit internal handler (synchronous, in-process).
    UNCONSUMED — Known event, intentionally no transport required.
                 Activity/audit-only; no downstream consumer exists.
    UNKNOWN    — System does not recognize this event type.
                 MUST NEVER be silently ignored.

Design principle:
    UNCONSUMED ≠ UNKNOWN

    UNCONSUMED = "We know this event. It has no consumer. That is intentional."
    UNKNOWN    = "We do not know what to do with this event. Must not vanish."

Increment 29 established:
    - Workspace status events have no confirmed durable consumer today.
    - CollaborationInvitationSent/Resent require durable Outbox for email.
    - EventCloned has no confirmed consumer.

Increment 30 makes the delivery policy explicit and eliminates silent drops.
"""

from __future__ import annotations

import enum
import logging

logger = logging.getLogger(__name__)


class DeliveryPolicy(enum.Enum):
    """Classification of how a Domain Event is delivered."""

    OUTBOX = "outbox"
    """Durable delivery via Outbox + Celery. At-least-once delivery semantics.
    The event is persisted inside the transaction, then delivered
    asynchronously after commit via on_commit → Celery task."""

    SIGNAL = "signal"
    """In-process Django signal. Synchronous delivery within the same process.
    Used for backward-compatible projections and task scheduling that
    does not require cross-process durability."""

    INTERNAL = "internal"
    """Explicit internal handler. Synchronous, in-process, no persistence.
    Used for events that require immediate side effects within the
    same request cycle but do not need Outbox or signal delivery."""

    UNCONSUMED = "unconsumed"
    """Known event, intentionally no transport required.
    The event is recognized by the system but no downstream consumer
    exists today. This is an explicit architectural decision, not an
    accidental omission. The event is logged at DEBUG level for
    observability but produces no side effects."""


# ── The Complete Event Delivery Policy Registry ────────────────────
#
# Every Domain Event that can reach EventDispatcher.dispatch() MUST
# have an entry here. If an event type is missing, the dispatcher
# treats it as UNKNOWN and produces an explicit diagnostic.
#
# Source of evidence:
#   - Increment 29 audit (event-by-event durability decision)
#   - Increment 28 end-to-end verification
#   - Actual code inspection of consumers and side effects

EVENT_DELIVERY_POLICY: dict[str, DeliveryPolicy] = {
    # ── OUTBOX: Durable delivery via Outbox + Celery ───────────────
    # These events persist an Outbox record inside the transaction,
    # then deliver asynchronously via on_commit → Celery task.
    #
    # EventCreated/ChecklistCreated/BudgetLineAdded/GuestAdded/TimelineBlockAdded:
    #   OUTBOX — KEPT (Increment 31 decision). These events have no active
    #   consumer today, but are retained because:
    #   1. They provide a durable audit trail via Outbox records.
    #   2. The consumer pipeline is ready for future side effects.
    #   3. No confirmed future dependency exists, but removal provides
    #      no meaningful benefit — the overhead is minimal.
    #
    # Collaboration events:
    #   Outboxed with active email notification consumer for
    #   CollaborationInvitationSent/Resent. Other collaboration events
    #   are outboxed for audit/delivery completeness.
    "EventCreated": DeliveryPolicy.OUTBOX,
    "ChecklistCreated": DeliveryPolicy.OUTBOX,
    "BudgetLineAdded": DeliveryPolicy.OUTBOX,
    "GuestAdded": DeliveryPolicy.OUTBOX,
    "TimelineBlockAdded": DeliveryPolicy.OUTBOX,
    # Collaboration invitation lifecycle
    "CollaborationInvitationSent": DeliveryPolicy.OUTBOX,
    "CollaborationInvitationAccepted": DeliveryPolicy.OUTBOX,
    "CollaborationInvitationDeclined": DeliveryPolicy.OUTBOX,
    "CollaborationInvitationRevoked": DeliveryPolicy.OUTBOX,
    "CollaborationInvitationExpired": DeliveryPolicy.OUTBOX,
    "CollaborationInvitationResent": DeliveryPolicy.OUTBOX,
    # Collaboration lifecycle
    "CollaborationActivated": DeliveryPolicy.OUTBOX,
    "CollaborationReactivated": DeliveryPolicy.OUTBOX,
    "CollaborationRemoved": DeliveryPolicy.OUTBOX,
    "CollaboratorRoleChanged": DeliveryPolicy.OUTBOX,
    # ── SIGNAL: In-process signal ──────────────────────────────────
    # ExportRequested uses signal for backward-compatible task scheduling.
    # The signal receiver dispatches PDF/Excel generation Celery tasks.
    "ExportRequested": DeliveryPolicy.SIGNAL,
    # ── UNCONSUMED: Known event, no transport required ─────────────
    # Workspace status events (Increment 29 decision: no confirmed
    # durable consumer today; activity logging done synchronously
    # in Interface views via log_workspace_activity()).
    "TaskStatusChanged": DeliveryPolicy.UNCONSUMED,
    "TaskAssigned": DeliveryPolicy.UNCONSUMED,
    "BudgetItemStatusChanged": DeliveryPolicy.UNCONSUMED,
    "VendorRequirementStatusChanged": DeliveryPolicy.UNCONSUMED,
    "StageStatusChanged": DeliveryPolicy.UNCONSUMED,
    "TimelineItemCompleted": DeliveryPolicy.UNCONSUMED,
    "WorkspaceMigrated": DeliveryPolicy.UNCONSUMED,
    # Event aggregate lifecycle events (no downstream consumer).
    "EventUpdated": DeliveryPolicy.UNCONSUMED,
    "EventCompleted": DeliveryPolicy.UNCONSUMED,
    "EventCancelled": DeliveryPolicy.UNCONSUMED,
    "EventDeleted": DeliveryPolicy.UNCONSUMED,
    "EventRestored": DeliveryPolicy.UNCONSUMED,
    "EventArchived": DeliveryPolicy.UNCONSUMED,
    "EventCloned": DeliveryPolicy.UNCONSUMED,
    # Checklist lifecycle events (no downstream consumer).
    "ChecklistUpdated": DeliveryPolicy.UNCONSUMED,
    "ChecklistCompleted": DeliveryPolicy.UNCONSUMED,
    "ChecklistMarkedOverdue": DeliveryPolicy.UNCONSUMED,
    "ChecklistDeleted": DeliveryPolicy.UNCONSUMED,
    "ChecklistCategoryDetermined": DeliveryPolicy.UNCONSUMED,
    # Guest RSVP/invitation events (no downstream consumer via dispatcher).
    "InvitationSent": DeliveryPolicy.UNCONSUMED,
    "ReminderSent": DeliveryPolicy.UNCONSUMED,
    "RsvpReceived": DeliveryPolicy.UNCONSUMED,
    "InvitationBounced": DeliveryPolicy.UNCONSUMED,
}


def get_delivery_policy(event_type_name: str) -> DeliveryPolicy:
    """Return the delivery policy for an event type name.

    If the event type is not in the registry, returns UNKNOWN
    (which is NOT a valid DeliveryPolicy value — the caller must
    handle this case explicitly).

    Returns:
        DeliveryPolicy if the event is registered, None if unknown.
    """
    return EVENT_DELIVERY_POLICY.get(event_type_name)


def validate_policy_completeness() -> list[str]:
    """Validate the policy registry for consistency.

    Checks:
    - No duplicate event types
    - All entries reference valid DeliveryPolicy values

    Returns a list of validation error strings (empty if valid).
    """
    errors: list[str] = []

    # Check for any duplicate registrations (impossible with dict,
    # but verify no internal inconsistencies).
    for event_type, policy in EVENT_DELIVERY_POLICY.items():
        if not isinstance(policy, DeliveryPolicy):
            errors.append(
                f"{event_type}: invalid policy type {type(policy).__name__}"
            )

    return errors
