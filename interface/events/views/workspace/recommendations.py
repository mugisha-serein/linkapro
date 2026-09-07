"""Workspace vendor recommendation views."""

from rest_framework.response import Response

from ..base import PlannerWorkspaceView


class EventVendorRecommendationView(PlannerWorkspaceView):
    def get(self, request, event_id):
        event = self.get_event(request, event_id)
        if not event:
            return self.not_found()

        # Route through Infrastructure read port.
        from interface.events.services.factories import (
            _get_vendor_recommendation_reader,
        )
        reader = _get_vendor_recommendation_reader()
        requirement_id = request.query_params.get("requirement_id")
        result = reader.get_recommendations(
            event_id=event.id,
            category=request.query_params.get("category"),
            requirement_id=requirement_id,
        )

        # Convert to API response format (preserving existing contract).
        results = [
            {
                "id": str(r.vendor_id),
                "business_name": r.business_name,
                "category": r.category,
                "service_area": r.service_area,
                "starting_price": r.starting_price,
                "currency": r.currency,
                "score": r.score,
                "score_breakdown": r.score_breakdown,
            }
            for r in result.results
        ]
        return Response({"count": result.count, "results": results})
