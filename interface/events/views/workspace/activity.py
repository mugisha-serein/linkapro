"""Workspace activity log views."""

from rest_framework.response import Response

from ..base import PlannerWorkspaceView


class EventActivityView(PlannerWorkspaceView):
    def get(self, request, event_id):
        event = self.get_event(request, event_id)
        if not event:
            return self.not_found()

        # Route through Infrastructure read port.
        from interface.events.services.factories import _get_activity_reader
        reader = _get_activity_reader()
        items = reader.get_recent_activity(event.id, limit=100)

        return Response(
            {
                "count": len(items),
                "results": [
                    {
                        "id": str(item.id),
                        "action": item.action,
                        "entity_type": item.entity_type,
                        "entity_id": str(item.entity_id) if item.entity_id else None,
                        "details": item.details,
                        "actor_name": item.actor_name,
                        "created_at": item.created_at,
                    }
                    for item in items
                ],
            }
        )
