"""Application command/query handlers for event vendor assignments.

Enforces authorization through the capability-based model.
All mutations go through Domain → Repository.
"""

import logging
import uuid

from application.events.event.vendor_assignment_commands import (
    AssignVendorCommand,
    CountVendorsLinkedQuery,
    ListVendorAssignmentsQuery,
    RemoveVendorAssignmentCommand,
    UpdateVendorAssignmentCommand,
)
from application.events.shared.authorization import (
    AuthorizationError,
    require_capability,
)
from domain.events.collaboration.interfaces import CollaboratorRepository
from domain.events.collaboration.value_objects import Capability
from domain.events.event.interfaces import IEventRepository
from domain.events.event.vendor_assignment import (
    DuplicateVendorAssignment,
    EventVendorAssignment,
    InvalidVendorAssignmentTransition,
    VendorAssignmentNotFound,
    VendorAssignmentStatus,
)
from domain.events.event.vendor_assignment_interfaces import IVendorAssignmentRepository

logger = logging.getLogger(__name__)


class VendorAssignmentCommandHandlers:
    def __init__(
        self,
        vendor_assignment_repo: IVendorAssignmentRepository,
        event_repo: IEventRepository,
        collaborator_repo: CollaboratorRepository | None = None,
    ):
        self.vendor_assignment_repo = vendor_assignment_repo
        self.event_repo = event_repo
        self.collaborator_repo = collaborator_repo

    def assign_vendor(self, cmd: AssignVendorCommand) -> EventVendorAssignment:
        """Assign a vendor to an event. Requires EDIT_EVENT capability."""
        event = self.event_repo.get_by_id(cmd.event_id)
        if not event:
            from domain.events.event.errors import EventNotFound
            raise EventNotFound("Event not found")

        require_capability(
            capability=Capability.EDIT_EVENT,
            event_planner_id=event.planner_id,
            actor_id=cmd.actor_id,
            event_id=cmd.event_id,
            collaborator_repo=self.collaborator_repo,
        )

        # Check for duplicate assignment
        existing = self.vendor_assignment_repo.get_by_event_and_vendor(
            cmd.event_id, cmd.vendor_id
        )
        if existing:
            raise DuplicateVendorAssignment(
                f"Vendor {cmd.vendor_id} is already assigned to event {cmd.event_id}."
            )

        assignment = EventVendorAssignment(
            id=uuid.uuid4(),
            event_id=cmd.event_id,
            vendor_id=cmd.vendor_id,
            notes=cmd.notes,
        )
        return self.vendor_assignment_repo.save(assignment)

    def update_assignment(
        self, cmd: UpdateVendorAssignmentCommand
    ) -> EventVendorAssignment:
        """Update a vendor assignment's status or notes."""
        assignment = self.vendor_assignment_repo.get_by_id(cmd.assignment_id)
        if not assignment:
            raise VendorAssignmentNotFound("Vendor assignment not found")
        if assignment.event_id != cmd.event_id:
            raise VendorAssignmentNotFound("Vendor assignment not found for this event")

        event = self.event_repo.get_by_id(cmd.event_id)
        if not event:
            from domain.events.event.errors import EventNotFound
            raise EventNotFound("Event not found")

        require_capability(
            capability=Capability.EDIT_EVENT,
            event_planner_id=event.planner_id,
            actor_id=cmd.actor_id,
            event_id=cmd.event_id,
            collaborator_repo=self.collaborator_repo,
        )

        if cmd.status is not None:
            target = VendorAssignmentStatus(cmd.status)
            assignment.transition_status(target)
        if cmd.notes is not None:
            assignment.update_notes(cmd.notes)

        return self.vendor_assignment_repo.save(assignment)

    def remove_assignment(self, cmd: RemoveVendorAssignmentCommand) -> None:
        """Remove a vendor assignment from an event."""
        assignment = self.vendor_assignment_repo.get_by_id(cmd.assignment_id)
        if not assignment:
            raise VendorAssignmentNotFound("Vendor assignment not found")
        if assignment.event_id != cmd.event_id:
            raise VendorAssignmentNotFound("Vendor assignment not found for this event")

        event = self.event_repo.get_by_id(cmd.event_id)
        if not event:
            from domain.events.event.errors import EventNotFound
            raise EventNotFound("Event not found")

        require_capability(
            capability=Capability.EDIT_EVENT,
            event_planner_id=event.planner_id,
            actor_id=cmd.actor_id,
            event_id=cmd.event_id,
            collaborator_repo=self.collaborator_repo,
        )

        self.vendor_assignment_repo.delete(cmd.assignment_id)


class VendorAssignmentQueryHandlers:
    def __init__(
        self,
        vendor_assignment_repo: IVendorAssignmentRepository,
        event_repo: IEventRepository,
        collaborator_repo: CollaboratorRepository | None = None,
    ):
        self.vendor_assignment_repo = vendor_assignment_repo
        self.event_repo = event_repo
        self.collaborator_repo = collaborator_repo

    def list_assignments(
        self, cmd: ListVendorAssignmentsQuery
    ) -> list[EventVendorAssignment]:
        """List all vendor assignments for an event."""
        event = self.event_repo.get_by_id(cmd.event_id)
        if not event:
            from domain.events.event.errors import EventNotFound
            raise EventNotFound("Event not found")

        # Authorization: owner or any collaborator can read
        if event.planner_id != cmd.actor_id:
            if self.collaborator_repo is not None:
                collab = self.collaborator_repo.get_by_event_and_user(
                    cmd.event_id, cmd.actor_id
                )
                if not collab or not collab.is_active:
                    raise AuthorizationError("You do not have access to this event.")
            else:
                raise AuthorizationError("You do not have access to this event.")

        return self.vendor_assignment_repo.list_by_event(cmd.event_id)

    def count_linked_vendors(self, cmd: CountVendorsLinkedQuery) -> int:
        """Count distinct vendors linked to a planner's events."""
        return self.vendor_assignment_repo.count_distinct_vendors_by_planner(
            cmd.planner_id
        )
