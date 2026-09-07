"""Dashboard summary view for Events."""
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from interface.common.permissions import IsPlanner
from interface.events.response_serializers import serialize_dashboard_summary_dto
from ..services import get_query_handlers


class DashboardSummaryView(APIView):
    permission_classes = [IsAuthenticated, IsPlanner]

    def get(self, request):
        handlers = get_query_handlers()
        summary = handlers.get_dashboard_summary(request.user.id)
        data = serialize_dashboard_summary_dto(summary)
        # vendors_linked_count is now calculated inside get_dashboard_summary
        # via the application query handler — no direct ORM access needed.
        return Response(data)
