"""Workspace upgrade / migration views."""

from rest_framework.response import Response

from ..base import PlannerWorkspaceView


class WorkspaceUpgradeStatusView(PlannerWorkspaceView):
    def get(self, request, event_id):
        from interface.events.services import get_check_workspace_upgrade_handler

        event = self.get_event(request, event_id)
        if not event:
            return self.not_found()
        handler = get_check_workspace_upgrade_handler()
        result = handler.check(event_id=event.id, actor_id=request.user.id)
        return Response(result)


class WorkspaceUpgradeView(PlannerWorkspaceView):
    def post(self, request, event_id):
        from interface.events.services import get_migrate_workspace_handler

        event = self.get_event(request, event_id)
        if not event:
            return self.not_found()
        handler = get_migrate_workspace_handler()
        result = handler.migrate(event_id=event.id, actor_id=request.user.id)
        return Response(result)
