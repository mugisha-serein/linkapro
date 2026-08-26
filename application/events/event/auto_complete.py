"""Automatic completion of due ACTIVE events.

Finds ACTIVE events whose event_date has passed and transitions them
to COMPLETED. Idempotent, transactional, and safe to retry.
"""

import logging

from application.events.event.dtos import EventDTO
from application.events.event.mappers import to_event_dto
from domain.events.event.entity import Event
from domain.events.event.interfaces import IEventRepository
from domain.events.event.status import EventStatus
from domain.shared.utils import utc_now

logger = logging.getLogger(__name__)


class AutoCompleteService:
    """Service that automatically completes due ACTIVE events.

    This service is designed to be called by a scheduler/management command.
    It is idempotent — calling it multiple times is safe.
    """

    def __init__(
        self,
        event_repo: IEventRepository,
        event_dispatcher,
    ):
        self.event_repo = event_repo
        self.event_dispatcher = event_dispatcher

    def complete_due_events(self) -> list[EventDTO]:
        """Find and complete all ACTIVE events whose event_date has passed.

        Returns a list of completed event DTOs.
        This method is idempotent — events already in COMPLETED state are skipped.
        """
        today = utc_now().date()
        due_events = self.event_repo.list_active_due_events(today)

        completed = []
        for event in due_events:
            try:
                event.complete()
                self.event_repo.save(event)
                self._dispatch_events(event)
                completed.append(to_event_dto(event))
                logger.info(
                    "Auto-completed event %s (%s)", event.id, event.name
                )
            except Exception:
                logger.exception(
                    "Failed to auto-complete event %s (%s)", event.id, event.name
                )

        return completed

    def _dispatch_events(self, event: Event) -> None:
        for domain_event in event.pull_events():
            self.event_dispatcher.dispatch(domain_event)
