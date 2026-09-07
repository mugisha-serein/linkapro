"""Vendor assignment views for Events."""
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from application.events.shared.authorization import AuthorizationError
from domain.events.event.errors import EventNotFound
from interface.common.permissions import IsEventOwner, IsPlanner
from interface.events.response_serializers import serialize_event_vendor_assignment
from interface.events.serializers import (
    AddEventVendorAssignmentSerializer,
    UpdateEventVendorAssignmentSerializer,
)
from ..services import (
    get_command_handlers,
    get_unit_of_work,
    get_vendor_assignment_query_handlers,
)

_NOT_FOUND_RESPONSE = Response({"error": "Not found"}, status=status.HTTP_404_NOT_FOUND)


class EventVendorAssignmentListCreateView(APIView):
    # READ: any collaborator.  WRITE: owner or co_planner.
    permission_classes = [IsAuthenticated, IsPlanner, IsEventOwner]

    def get(self, request, event_id):
        from application.events.event.vendor_assignment_commands import (
            ListVendorAssignmentsQuery,
        )
        handlers = get_vendor_assignment_query_handlers()
        cmd = ListVendorAssignmentsQuery(
            event_id=event_id, actor_id=request.user.id
        )
        assignments = handlers.list_assignments(cmd)
        return Response([
            serialize_event_vendor_assignment(a) for a in assignments
        ])

    def post(self, request, event_id):
        from application.events.event.vendor_assignment_commands import (
            AssignVendorCommand,
        )
        from domain.events.event.vendor_assignment import (
            DuplicateVendorAssignment,
        )
        serializer = AddEventVendorAssignmentSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            with get_unit_of_work() as uow:
                cmd = AssignVendorCommand(
                    event_id=event_id,
                    actor_id=request.user.id,
                    vendor_id=serializer.validated_data["vendor_id"],
                    notes=serializer.validated_data.get("notes"),
                )
                assignment = get_command_handlers().assign_vendor(cmd)
                uow.commit()
        except DuplicateVendorAssignment:
            # Idempotent: return existing assignment
            handlers = get_vendor_assignment_query_handlers()
            from application.events.event.vendor_assignment_commands import (
                ListVendorAssignmentsQuery,
            )
            assignments = handlers.list_assignments(
                ListVendorAssignmentsQuery(event_id=event_id, actor_id=request.user.id)
            )
            vendor_id = serializer.validated_data["vendor_id"]
            existing = next(
                (a for a in assignments if str(a.vendor_id) == str(vendor_id)), None
            )
            if existing:
                return Response(serialize_event_vendor_assignment(existing))
            return Response(
                {"error": "Vendor assignment already exists."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        except AuthorizationError as exc:
            return Response({"error": str(exc)}, status=status.HTTP_403_FORBIDDEN)
        except EventNotFound as exc:
            return Response({"error": str(exc)}, status=status.HTTP_404_NOT_FOUND)
        except Exception as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(
            serialize_event_vendor_assignment(assignment), status=status.HTTP_201_CREATED,
        )


class EventVendorAssignmentDetailView(APIView):
    # READ: any collaborator.  WRITE: owner or co_planner.
    permission_classes = [IsAuthenticated, IsPlanner, IsEventOwner]

    def patch(self, request, event_id, assignment_id):
        from application.events.event.vendor_assignment_commands import (
            UpdateVendorAssignmentCommand,
        )
        from domain.events.event.vendor_assignment import (
            VendorAssignmentNotFound,
            InvalidVendorAssignmentTransition,
        )
        serializer = UpdateEventVendorAssignmentSerializer(
            data=request.data, partial=True
        )
        serializer.is_valid(raise_exception=True)
        try:
            with get_unit_of_work() as uow:
                cmd = UpdateVendorAssignmentCommand(
                    assignment_id=assignment_id,
                    event_id=event_id,
                    actor_id=request.user.id,
                    status=serializer.validated_data.get("status"),
                    notes=serializer.validated_data.get("notes"),
                )
                assignment = get_command_handlers().update_vendor_assignment(cmd)
                uow.commit()
        except VendorAssignmentNotFound:
            return _NOT_FOUND_RESPONSE
        except InvalidVendorAssignmentTransition as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        except AuthorizationError as exc:
            return Response({"error": str(exc)}, status=status.HTTP_403_FORBIDDEN)
        except Exception as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(serialize_event_vendor_assignment(assignment))

    def delete(self, request, event_id, assignment_id):
        from application.events.event.vendor_assignment_commands import (
            RemoveVendorAssignmentCommand,
        )
        from domain.events.event.vendor_assignment import (
            VendorAssignmentNotFound,
        )
        try:
            with get_unit_of_work() as uow:
                cmd = RemoveVendorAssignmentCommand(
                    assignment_id=assignment_id,
                    event_id=event_id,
                    actor_id=request.user.id,
                )
                get_command_handlers().remove_vendor_assignment(cmd)
                uow.commit()
        except VendorAssignmentNotFound:
            return _NOT_FOUND_RESPONSE
        except AuthorizationError as exc:
            return Response({"error": str(exc)}, status=status.HTTP_403_FORBIDDEN)
        except Exception as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(status=status.HTTP_204_NO_CONTENT)
