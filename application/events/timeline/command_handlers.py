"""Timeline command handlers for the event planning application layer."""

import uuid

from application.events.shared.authorization import (
    AuthorizationError,
    require_owner_for_event,
    require_timeline_access,
    require_write_access_for_event,
)
from application.events.timeline.commands import (
    AddTimelineBlockCommand,
    DeleteTimelineBlockCommand,
    UpdateTimelineBlockCommand,
)
from application.events.timeline.dtos import TimelineBlockDTO
from application.events.timeline.mappers import to_timeline_dto
from domain.events.collaboration.interfaces import CollaboratorRepository
from domain.events.event.errors import EventNotFound
from domain.events.event.interfaces import IEventRepository
from domain.events.timeline.entity import TimelineBlock
from domain.events.timeline.errors import InvalidTimelineRange, TimelineBlockNotFound
from domain.events.timeline.events import TimelineBlockAdded
from domain.events.timeline.interfaces import ITimelineBlockRepository
from domain.shared.utils import utc_now


class TimelineCommandHandlers:
    def __init__(
        self,
        timeline_repo: ITimelineBlockRepository,
        event_dispatcher,
        event_repo: IEventRepository | None = None,
        collaborator_repo: CollaboratorRepository | None = None,
    ):
        self.timeline_repo = timeline_repo
        self.event_dispatcher = event_dispatcher
        self.event_repo = event_repo
        self.collaborator_repo = collaborator_repo

    def add_timeline_block(self, cmd: AddTimelineBlockCommand) -> TimelineBlockDTO:
        """Add a timeline block.  OWNER or co_planner with MANAGE_TIMELINE."""
        require_timeline_access(
            event_repo=self.event_repo,
            event_id=cmd.event_id,
            actor_id=cmd.actor_id,
            collaborator_repo=self.collaborator_repo,
        )

        existing = self.timeline_repo.list_by_event(cmd.event_id)
        max_order = max([b.order for b in existing], default=-1)
        block = TimelineBlock(
            id=uuid.uuid4(),
            event_id=cmd.event_id,
            title=cmd.title,
            start_time=cmd.start_time,
            end_time=cmd.end_time,
            description=cmd.description,
            location=cmd.location,
            order=max_order + 1,
        )
        saved = self.timeline_repo.save(block)
        self.event_dispatcher.dispatch(
            TimelineBlockAdded(
                block_id=saved.id, event_id=saved.event_id, occurred_at=utc_now()
            )
        )
        return to_timeline_dto(saved)

    def update_timeline_block(self, cmd: UpdateTimelineBlockCommand) -> TimelineBlockDTO:
        """Update a timeline block through the domain entity."""
        block = self.timeline_repo.get_by_id(cmd.block_id)
        if not block:
            raise TimelineBlockNotFound("Timeline block not found")
        if block.event_id != cmd.event_id:
            raise AuthorizationError(
                "Timeline block does not belong to this event."
            )
        require_timeline_access(
            event_repo=self.event_repo,
            event_id=cmd.event_id,
            actor_id=cmd.actor_id,
            collaborator_repo=self.collaborator_repo,
        )

        # Apply changes through domain methods where invariants exist.
        if cmd.title is not None:
            block.title = cmd.title
        if cmd.description is not None:
            block.description = cmd.description
        if cmd.location is not None:
            block.location = cmd.location
        if cmd.order is not None:
            block.order = cmd.order

        # Reschedule through the domain to enforce start < end + duration.
        start = cmd.start_time if cmd.start_time is not None else block.start_time
        end = cmd.end_time if cmd.end_time is not None else block.end_time
        if cmd.start_time is not None or cmd.end_time is not None:
            block.reschedule(start, end)

        saved = self.timeline_repo.save(block)
        return to_timeline_dto(saved)

    def delete_timeline_block(self, cmd: DeleteTimelineBlockCommand) -> None:
        """Delete a timeline block. OWNER or co_planner with MANAGE_TIMELINE."""
        block = self.timeline_repo.get_by_id(cmd.block_id)
        if not block:
            raise TimelineBlockNotFound("Timeline block not found")
        if block.event_id != cmd.event_id:
            raise AuthorizationError(
                "Timeline block does not belong to this event."
            )
        require_timeline_access(
            event_repo=self.event_repo,
            event_id=cmd.event_id,
            actor_id=cmd.actor_id,
            collaborator_repo=self.collaborator_repo,
        )
        self.timeline_repo.delete(cmd.block_id)
