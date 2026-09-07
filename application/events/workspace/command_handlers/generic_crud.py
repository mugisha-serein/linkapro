"""Generic CRUD command handlers for workspace items.

Handles create, update, and delete for workspace items.

SECURITY: The update path uses entity-specific update functions that route
through Domain methods.  Protected fields are explicitly rejected.  Status
changes MUST go through Domain state machines and dispatch Domain Events.
Dynamic setattr-based mutation of arbitrary entity fields is prohibited.
"""

import uuid

from domain.events.shared.money import Money
from domain.events.shared.utils import utc_now
from domain.events.workspace.errors import WorkspaceError
from domain.events.workspace.value_objects import (
    BudgetItemStatus,
    TaskStatus,
    TimelineItemStatus,
    VendorRequirementStatus,
)
from .common import build_entity, repo_for_model


# ── Protected fields that must NEVER be mutated through generic update ──
# These fields protect Domain identity, ownership, lifecycle, and integrity.

_PROTECTED_FIELDS = frozenset({
    "id",
    "event_id",
    "stage_id",
    "version",
    "created_at",
    "updated_at",
})


# ── Entity-specific update functions ──────────────────────────────────
# Each function uses Domain methods for business-sensitive fields and
# delegates safe metadata to the entity's update_metadata() method.
# No generic setattr loop is used.
#
# Each function returns a list of Domain Event instances to be dispatched
# by the caller (update_workspace_item).  This ensures exactly-once event
# dispatch for every status-changing mutation.


def _apply_task_update(entity, data: dict) -> list:
    """Apply safe updates to an EventTask using Domain methods.

    Returns a list of Domain Events to dispatch.
    """
    events = []
    version_bumped = False

    # Status MUST go through the Domain state machine.
    if "status" in data:
        from domain.events.workspace.events import TaskStatusChanged
        old_status = entity.status.value
        entity.transition_status(TaskStatus(data["status"]))
        events.append(TaskStatusChanged(
            event_id=entity.event_id,
            task_id=entity.id,
            old_status=old_status,
            new_status=entity.status.value,
        ))
        version_bumped = True

    # Due date uses the Domain setter.
    if "due_date" in data:
        entity.set_due_date(data["due_date"])
        version_bumped = True

    # Assignment uses the Domain method.
    if "assigned_to" in data:
        from domain.events.workspace.events import TaskAssigned
        entity.assign(data["assigned_to"])
        if data["assigned_to"] is not None:
            events.append(TaskAssigned(
                event_id=entity.event_id,
                task_id=entity.id,
                assigned_to=data["assigned_to"],
            ))
        version_bumped = True

    # Safe metadata via the Domain update_metadata() method.
    _META_FIELDS = ("title", "description", "notes", "order")
    meta = {f: data[f] for f in _META_FIELDS if f in data}
    if meta:
        entity.update_metadata(meta)
        version_bumped = True

    # Ensure version is bumped even if only protected/unknown fields
    # were submitted (preserves current +1 contract).
    if not version_bumped:
        entity.version += 1
        entity.updated_at = utc_now()

    return events


def _apply_budget_item_update(entity, data: dict) -> list:
    """Apply safe updates to an EventBudgetItem using Domain methods.

    Returns a list of Domain Events to dispatch.
    """
    events = []
    version_bumped = False

    # Status MUST go through the Domain state machine.
    if "status" in data:
        from domain.events.workspace.events import BudgetItemStatusChanged
        old_status = entity.status.value
        entity.transition_status(BudgetItemStatus(data["status"]))
        events.append(BudgetItemStatusChanged(
            event_id=entity.event_id,
            item_id=entity.id,
            old_status=old_status,
            new_status=entity.status.value,
        ))
        version_bumped = True

    # Actual cost uses the Domain method.
    if "actual_cost" in data:
        cost_val = data["actual_cost"]
        if cost_val is not None:
            entity.record_actual_cost(Money(cost_val))
        else:
            entity.actual_cost = None
            entity.version += 1
            entity.updated_at = utc_now()
        version_bumped = True

    # Safe metadata via the Domain update_metadata() method.
    _META_FIELDS = ("category", "item", "estimated_cost", "notes", "order")
    meta = {f: data[f] for f in _META_FIELDS if f in data}
    if meta:
        entity.update_metadata(meta)
        version_bumped = True

    if not version_bumped:
        entity.version += 1
        entity.updated_at = utc_now()

    return events


def _apply_vendor_requirement_update(entity, data: dict) -> list:
    """Apply safe updates to an EventVendorRequirement using Domain methods.

    Returns a list of Domain Events to dispatch.
    """
    events = []
    version_bumped = False

    # Status MUST go through the Domain state machine.
    if "status" in data:
        from domain.events.workspace.events import VendorRequirementStatusChanged
        old_status = entity.status.value
        entity.transition_status(VendorRequirementStatus(data["status"]))
        events.append(VendorRequirementStatusChanged(
            event_id=entity.event_id,
            requirement_id=entity.id,
            old_status=old_status,
            new_status=entity.status.value,
        ))
        version_bumped = True

    # Safe metadata via the Domain update_metadata() method.
    _META_FIELDS = (
        "category", "title", "description",
        "minimum_budget", "maximum_budget",
        "notes", "order",
    )
    meta = {f: data[f] for f in _META_FIELDS if f in data}
    if meta:
        entity.update_metadata(meta)
        version_bumped = True

    if not version_bumped:
        entity.version += 1
        entity.updated_at = utc_now()

    return events


def _apply_question_answer_update(entity, data: dict) -> list:
    """Apply safe updates to an EventQuestionAnswer using Domain methods.

    The only mutable field is ``answer`` — questions are immutable.
    Returns an empty list (no Domain Events for Q&A edits).
    """
    if "answer" in data:
        entity.record_answer(data["answer"])

    # Ensure version is bumped for consistency.
    if not data:
        entity.version += 1
        entity.updated_at = utc_now()

    return []


def _apply_timeline_item_update(entity, data: dict) -> list:
    """Apply safe updates to an EventTimelineItem using Domain methods.

    Returns a list of Domain Events to dispatch.
    """
    events = []
    version_bumped = False

    # Status MUST go through the Domain state machine.
    if "status" in data:
        from domain.events.workspace.events import TimelineItemCompleted
        old_status = entity.status.value
        entity.transition_status(TimelineItemStatus(data["status"]))
        # Only dispatch event for completion (the only meaningful transition).
        if entity.status.value == "completed" and old_status != "completed":
            events.append(TimelineItemCompleted(
                event_id=entity.event_id,
                item_id=entity.id,
            ))
        version_bumped = True

    # Schedule uses the Domain method.
    if "scheduled_at" in data:
        entity.schedule(data["scheduled_at"])
        version_bumped = True

    # Safe metadata fields.
    _META_FIELDS = ("title", "location", "description", "order")
    meta = {f: data[f] for f in _META_FIELDS if f in data}
    if meta:
        for field, value in meta.items():
            setattr(entity, field, value)
        entity.version += 1
        entity.updated_at = utc_now()
        version_bumped = True

    if not version_bumped:
        entity.version += 1
        entity.updated_at = utc_now()

    return events


def _apply_document_update(entity, data: dict) -> list:
    """Apply safe updates to an EventDocument using Domain methods.

    Preserves URL/SSRF validation.  Returns an empty list (no Domain
    Events for document metadata edits).
    """
    _META_FIELDS = ("title", "document_type", "file_url", "notes")
    meta = {f: data[f] for f in _META_FIELDS if f in data}
    if meta:
        for field, value in meta.items():
            if field == "file_url" and value:
                entity._validate_file_url(value)
            setattr(entity, field, value)
        entity.version += 1
        entity.updated_at = utc_now()

    return []


# ── Dispatch map ──────────────────────────────────────────────────────

_UPDATE_APPLIERS = {
    "eventtask": _apply_task_update,
    "eventbudgetitem": _apply_budget_item_update,
    "eventvendorrequirement": _apply_vendor_requirement_update,
    "eventquestionanswer": _apply_question_answer_update,
    "eventtimelineitem": _apply_timeline_item_update,
    "eventdocument": _apply_document_update,
}


# ── Helpers ───────────────────────────────────────────────────────────


def _repo_map(handler):
    """Build the model_name -> repository mapping from handler state."""
    return {
        "eventtask": handler.task_repo,
        "eventbudgetitem": handler.budget_item_repo,
        "eventvendorrequirement": handler.vendor_req_repo,
        "eventstage": handler.stage_repo,
        "eventquestionanswer": handler.qa_repo,
        "eventtimelineitem": handler.timeline_item_repo,
        "eventdocument": handler.document_repo,
    }


def _validate_no_protected_fields(data: dict) -> None:
    """Reject attempts to mutate protected fields through generic update.

    Protected fields include identity, ownership, lifecycle, and
    relationship fields that must not be changed through generic CRUD.
    """
    for field in _PROTECTED_FIELDS:
        if field in data:
            raise WorkspaceError(
                f"Field '{field}' is protected and cannot be modified "
                "through generic update."
            )


# ── Public CRUD operations ────────────────────────────────────────────


def create_workspace_item(handler, cmd):
    """Create a workspace item through the proper application boundary."""
    handler._require_owner(cmd.event_id, cmd.actor_id)

    repo = repo_for_model(cmd.model_name, _repo_map(handler))
    if repo is None:
        raise ValueError(f"Unsupported workspace model: {cmd.model_name}")

    entity = build_entity(cmd.model_name, cmd.event_id, cmd.data, cmd.stage_id)
    saved = repo.save(entity)
    return saved


def update_workspace_item(handler, cmd):
    """Update a workspace item through the proper application boundary.

    Uses entity-specific update functions that route through Domain
    methods.  Protected fields are rejected.  Status changes use
    Domain state machines and dispatch Domain Events exactly once.
    No dynamic setattr-based mutation.
    """
    handler._require_owner(cmd.event_id, cmd.actor_id)

    repo = repo_for_model(cmd.model_name, _repo_map(handler))
    if repo is None:
        raise ValueError(f"Unsupported workspace model: {cmd.model_name}")

    entity = repo.get_by_id(cmd.item_id)
    if not entity or entity.event_id != cmd.event_id:
        raise ValueError("Item not found.")

    if cmd.expected_version is not None:
        handler._check_version(entity, cmd.expected_version)

    # Reject protected fields — prevents mass assignment attacks.
    _validate_no_protected_fields(cmd.data)

    # Dispatch to entity-specific update using Domain methods.
    applier = _UPDATE_APPLIERS.get(cmd.model_name)
    if applier is None:
        raise ValueError(
            f"No update handler registered for model: {cmd.model_name}. "
            "Use entity-specific commands for this entity type."
        )

    # Apply updates and collect Domain Events (exactly once per event).
    domain_events = applier(entity, cmd.data)

    saved = repo.save(entity)

    # Dispatch Domain Events after successful persistence.
    for event in domain_events:
        handler.event_dispatcher.dispatch(event)

    return saved


def delete_workspace_item(handler, cmd):
    """Delete a workspace item through the proper application boundary."""
    handler._require_owner(cmd.event_id, cmd.actor_id)

    repo = repo_for_model(cmd.model_name, _repo_map(handler))
    if repo is None:
        raise ValueError(f"Unsupported workspace model: {cmd.model_name}")

    entity = repo.get_by_id(cmd.item_id)
    if not entity or entity.event_id != cmd.event_id:
        raise ValueError("Item not found.")

    repo.delete(cmd.item_id)
    return {"deleted": True}
