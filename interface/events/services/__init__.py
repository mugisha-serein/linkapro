"""Event context services — composition root and compatibility surface.

This package replaced the monolithic ``services.py``.

Sub-modules:
    factories   — dependency construction (repos, handlers, adapters, UoW)
    facades     — thin backward-compatible delegation facades

All imports from the old ``interface.events.services`` module continue to
work through this compatibility surface.  No implementation is duplicated.
"""

from interface.events.services.factories import (  # noqa: F401
    # Repository factories
    _get_budget_item_repo,
    _get_collaborator_invitation_repo,
    _get_collaborator_repo,
    _get_event_repo,
    _get_task_repo,
    _get_vendor_assignment_repo,
    _get_vendor_event_reader,
    _get_vendor_req_repo,
    _get_vendor_timeline_reader,
    _get_workspace_generator,
    # Command handler factories
    get_budget_command_handlers,
    get_checklist_command_handlers,
    get_clone_event_handler,
    get_collaboration_command_handlers,
    get_event_command_handlers,
    get_guest_command_handlers,
    get_invitation_command_handlers,
    get_timeline_command_handlers,
    get_vendor_assignment_command_handlers,
    get_workspace_command_handlers,
    # Query handler factories
    get_budget_query_handlers,
    get_checklist_query_handlers,
    get_collaboration_query_handlers,
    get_event_query_handlers,
    get_guest_query_handlers,
    get_invitation_query_handlers,
    get_timeline_query_handlers,
    get_vendor_assignment_query_handlers,
    # Workspace use-case handler factories
    get_generate_workspace_handler,
    get_check_workspace_upgrade_handler,
    get_migrate_workspace_handler,
    # Other factories
    get_stage_repo,
    get_unit_of_work,
)

from interface.events.services.facades import (  # noqa: F401
    _EventCommandFacade,
    _EventQueryFacade,
)


def get_command_handlers():
    """Create and return a fresh command facade."""
    return _EventCommandFacade()


def get_query_handlers():
    """Create and return a fresh query facade."""
    return _EventQueryFacade()
