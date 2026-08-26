"""Management command to automatically complete due ACTIVE events.

Finds ACTIVE events whose event_date has passed and transitions them
to COMPLETED. Idempotent, transactional, and safe to retry.

Usage:
    python manage.py complete_due_events
"""

import logging

from django.core.management.base import BaseCommand, CommandError

from application.events.event.auto_complete import AutoCompleteService
from infrastructure.events.dispatcher import EventDispatcher
from infrastructure.events.repos.event.event_repository import EventRepository

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = (
        "Automatically complete ACTIVE events whose event_date has passed. "
        "Idempotent — safe to run multiple times."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Show which events would be completed without actually completing them.",
        )

    def handle(self, *args, **options):
        dry_run = options["dry_run"]

        event_repo = EventRepository()
        event_dispatcher = EventDispatcher()
        service = AutoCompleteService(
            event_repo=event_repo,
            event_dispatcher=event_dispatcher,
        )

        if dry_run:
            from domain.shared.utils import utc_now

            today = utc_now().date()
            due_events = event_repo.list_active_due_events(today)
            if not due_events:
                self.stdout.write(self.style.SUCCESS("No due events found."))
                return
            self.stdout.write(
                self.style.WARNING(
                    f"Dry run: {len(due_events)} event(s) would be completed:"
                )
            )
            for event in due_events:
                self.stdout.write(
                    f"  - {event.name} (id={event.id}, date={event.event_date})"
                )
            return

        try:
            completed = service.complete_due_events()
            if completed:
                self.stdout.write(
                    self.style.SUCCESS(
                        f"Successfully completed {len(completed)} event(s)."
                    )
                )
                for dto in completed:
                    self.stdout.write(
                        f"  - {dto.name} (id={dto.id})"
                    )
            else:
                self.stdout.write(self.style.SUCCESS("No due events to complete."))
        except Exception as exc:
            raise CommandError(f"Failed to complete due events: {exc}") from exc
