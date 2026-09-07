"""Workspace service — thin Interface-level helper.

All workspace generation, upgrade checking, and migration logic has been
moved to the correct architectural layers:

  - WorkspaceGenerationPort → DjangoWorkspaceGenerator (Infrastructure)
  - GenerateWorkspaceHandler, CheckWorkspaceUpgradeHandler,
    MigrateWorkspaceHandler (Application)

This module now ONLY contains ``log_workspace_activity``, which is a
thin compatibility wrapper that delegates to the existing
``DjangoActivityLogger`` (Infrastructure) via the ``ActivityLogPort``
abstraction.

The Interface layer NEVER directly writes to EventActivityLog.
"""


def log_workspace_activity(event, actor, action, instance, details=None):
    """Record an activity log entry for a workspace mutation.

    Delegates to ``DjangoActivityLogger`` which implements
    ``ActivityLogPort``.  The Interface layer no longer directly
    performs persistence — it only extracts IDs from the passed
    ORM model objects and forwards them to the Infrastructure logger.
    """
    from infrastructure.events.activity_logger import DjangoActivityLogger

    # Extract entity type from Django ORM model metadata, or fall back to class name.
    entity_type = getattr(getattr(instance, "_meta", None), "model_name", None)
    if entity_type is None:
        entity_type = type(instance).__name__.lower()

    logger = DjangoActivityLogger()
    logger.log(
        event_id=event.id,
        actor_id=getattr(actor, "id", None),
        action=action,
        entity_type=entity_type,
        entity_id=getattr(instance, "id", None),
        details=details or {},
    )
