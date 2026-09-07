"""Vendor requirement command handlers.

Handles vendor requirement status transitions.
"""

from application.events.workspace.commands import TransitionVendorRequirementStatusCommand
from application.events.workspace.dtos import VendorRequirementDTO
from application.events.workspace.mappers import to_vendor_requirement_dto
from domain.events.workspace.errors import VendorRequirementNotFoundError
from domain.events.workspace.events import VendorRequirementStatusChanged
from domain.events.workspace.value_objects import VendorRequirementStatus


def transition_vendor_requirement_status(
    handler, cmd: TransitionVendorRequirementStatusCommand
) -> VendorRequirementDTO:
    """Transition vendor requirement to a target status."""
    handler._require_owner(cmd.event_id, cmd.actor_id)

    req = handler.vendor_req_repo.get_by_id(cmd.requirement_id)
    if not req or req.event_id != cmd.event_id:
        raise VendorRequirementNotFoundError("Vendor requirement not found.")

    handler._check_version(req, cmd.expected_version)

    old_status = req.status
    req.transition_status(VendorRequirementStatus(cmd.target_status))
    saved = handler.vendor_req_repo.save(req)

    handler.event_dispatcher.dispatch(
        VendorRequirementStatusChanged(
            event_id=cmd.event_id,
            requirement_id=saved.id,
            old_status=old_status.value,
            new_status=saved.status.value,
            changed_by=cmd.actor_id,
        )
    )
    return to_vendor_requirement_dto(saved)
