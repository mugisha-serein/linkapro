"""Shared helpers for workspace command handlers.

Centralizes:
- Owner authorization (workspace is OWNER-ONLY)
- Optimistic locking version checks
- Generic repository resolution
- Generic entity building
"""

from application.events.shared.authorization import require_owner_for_event
from domain.events.workspace.errors import ConcurrencyConflict


def require_owner(event_repo, event_id, actor_id):
    """Enforce OWNER-only authorization for workspace mutations."""
    require_owner_for_event(
        event_repo=event_repo,
        event_id=event_id,
        actor_id=actor_id,
    )


def check_version(entity, expected_version):
    """Verify optimistic locking version matches.

    Raises ConcurrencyConflict if versions do not match.
    """
    if entity.version != expected_version:
        raise ConcurrencyConflict(
            f"Version conflict: expected {expected_version}, "
            f"actual {entity.version}. Please refresh and try again."
        )


def repo_for_model(model_name: str, repos: dict):
    """Map a model name string to the correct repository instance.

    Parameters
    ----------
    model_name : str
        Django model name (e.g. ``'eventtask'``).
    repos : dict
        Mapping of model names to repository instances.
    """
    return repos.get(model_name)


def build_entity(model_name: str, event_id, data: dict, stage_id=None):
    """Build a domain entity from the given model name and data.

    This is used by the generic CRUD create path.
    """
    import uuid as _uuid
    from domain.events.workspace.entity import (
        EventDocument,
        EventQuestionAnswer,
        EventTask,
        EventBudgetItem,
        EventTimelineItem,
        EventVendorRequirement,
    )

    if model_name == "eventtask":
        return EventTask(
            id=_uuid.uuid4(),
            event_id=event_id,
            stage_id=stage_id,
            title=data.get("title", ""),
            description=data.get("description", ""),
            due_date=data.get("due_date"),
            assigned_to=data.get("assigned_to", ""),
            notes=data.get("notes", ""),
            order=data.get("order", 0),
        )
    elif model_name == "eventbudgetitem":
        return EventBudgetItem(
            id=_uuid.uuid4(),
            event_id=event_id,
            stage_id=stage_id,
            category=data.get("category", ""),
            item=data.get("item", ""),
            estimated_cost=data.get("estimated_cost", 0),
            notes=data.get("notes", ""),
            order=data.get("order", 0),
        )
    elif model_name == "eventvendorrequirement":
        return EventVendorRequirement(
            id=_uuid.uuid4(),
            event_id=event_id,
            stage_id=stage_id,
            category=data.get("category", ""),
            title=data.get("title", ""),
            description=data.get("description", ""),
            minimum_budget=data.get("minimum_budget"),
            maximum_budget=data.get("maximum_budget"),
            order=data.get("order", 0),
        )
    elif model_name == "eventquestionanswer":
        return EventQuestionAnswer(
            id=_uuid.uuid4(),
            event_id=event_id,
            stage_id=stage_id,
            question=data.get("question", ""),
            answer=data.get("answer"),
        )
    elif model_name == "eventtimelineitem":
        return EventTimelineItem(
            id=_uuid.uuid4(),
            event_id=event_id,
            stage_id=stage_id,
            title=data.get("title", ""),
            scheduled_at=data.get("scheduled_at"),
            location=data.get("location", ""),
            description=data.get("description", ""),
            order=data.get("order", 0),
        )
    elif model_name == "eventdocument":
        return EventDocument(
            id=_uuid.uuid4(),
            event_id=event_id,
            stage_id=stage_id,
            title=data.get("title", ""),
            document_type=data.get("document_type", ""),
            file_url=data.get("file_url", ""),
            notes=data.get("notes", ""),
        )
    else:
        raise ValueError(f"Cannot build entity for: {model_name}")
