"""Budget management views for Events."""
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from application.events.budget.commands import UpdateBudgetLineCommand
from application.events.shared.authorization import AuthorizationError
from domain.events.budget.errors import (
    BudgetAmountExceedsLimit,
    BudgetLineNotFound,
    NegativeBudgetAmount,
)
from domain.events.event.errors import (
    EventNotFound,
    InvalidEventDetails,
    UnauthorizedMutation,
)
from interface.common.permissions import IsBudgetLineOwner, IsEventOwner, IsPlanner
from interface.events.response_serializers import serialize_budget_line_dto
from ..services import get_command_handlers, get_query_handlers, get_unit_of_work

_NOT_FOUND_RESPONSE = Response({"error": "Not found"}, status=status.HTTP_404_NOT_FOUND)


class BudgetLineListCreateView(APIView):
    # READ: any collaborator.  WRITE: owner or co_planner.
    permission_classes = [IsAuthenticated, IsPlanner, IsEventOwner]

    def get(self, request, event_id):
        handlers = get_query_handlers()
        lines = handlers.list_budget_lines(event_id)
        return Response([serialize_budget_line_dto(line) for line in lines])

    def post(self, request, event_id):
        from interface.events.serializers import AddBudgetLineSerializer
        serializer = AddBudgetLineSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            with get_unit_of_work() as uow:
                cmd = serializer.to_command(event_id=event_id, actor_id=request.user.id)
                command_handlers = get_command_handlers()
                line = command_handlers.add_budget_line(cmd)
                uow.commit()
        except (
            AuthorizationError,
            InvalidEventDetails,
            EventNotFound,
            UnauthorizedMutation,
            NegativeBudgetAmount,
            BudgetAmountExceedsLimit,
            BudgetLineNotFound,
        ) as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(serialize_budget_line_dto(line), status=status.HTTP_201_CREATED)


class BudgetLineDetailView(APIView):
    permission_classes = [IsAuthenticated, IsPlanner, IsBudgetLineOwner]

    def patch(self, request, line_id):
        handlers = get_query_handlers()
        line = handlers.budget_repo.get_by_id(line_id)
        if not line:
            return _NOT_FOUND_RESPONSE
        from interface.events.serializers import AddBudgetLineSerializer
        serializer = AddBudgetLineSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        try:
            with get_unit_of_work() as uow:
                cmd = UpdateBudgetLineCommand(
                    line_id=line.id,
                    event_id=line.event_id,
                    actor_id=request.user.id,
                    estimated_cost=serializer.validated_data.get("estimated_cost", None),
                    actual_cost=serializer.validated_data["actual_cost"]
                    if serializer.validated_data.get("actual_cost") is not None
                    else None,
                    notes=serializer.validated_data.get("notes"),
                )
                command_handlers = get_command_handlers()
                updated = command_handlers.update_budget_line(cmd)
                uow.commit()
        except (
            AuthorizationError,
            InvalidEventDetails,
            EventNotFound,
            UnauthorizedMutation,
            NegativeBudgetAmount,
            BudgetAmountExceedsLimit,
            BudgetLineNotFound,
        ) as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(serialize_budget_line_dto(updated))
