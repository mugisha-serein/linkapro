"""Management command to check the health of the event domain event outbox.

Usage::

    python manage.py check_outbox_health
    python manage.py check_outbox_health --stale-minutes 10
"""

from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from interface.events.models import EventDomainEventOutbox


class Command(BaseCommand):
    help = "Check the health of the event domain event outbox."

    def add_arguments(self, parser):
        parser.add_argument(
            "--stale-minutes",
            type=int,
            default=5,
            help="Minutes after which a PENDING row is considered stale (default: 5).",
        )

    def handle(self, *args, **options):
        stale_minutes = options["stale_minutes"]
        now = timezone.now()
        stale_cutoff = now - timedelta(minutes=stale_minutes)

        counts = {}
        for status_choice in EventDomainEventOutbox.Status:
            counts[status_choice.label] = EventDomainEventOutbox.objects.filter(
                status=status_choice
            ).count()

        stale_pending = EventDomainEventOutbox.objects.filter(
            status=EventDomainEventOutbox.Status.PENDING,
            created_at__lt=stale_cutoff,
        ).count()

        stuck_processing = EventDomainEventOutbox.objects.filter(
            status=EventDomainEventOutbox.Status.PROCESSING,
            updated_at__lt=stale_cutoff,
        ).count()

        self.stdout.write("=== Event Domain Event Outbox Health ===")
        for label, count in counts.items():
            self.stdout.write(f"  {label}: {count}")

        self.stdout.write(f"\n  Stale PENDING (>{stale_minutes}m): {stale_pending}")
        self.stdout.write(f"  Stuck PROCESSING (>{stale_minutes}m): {stuck_processing}")

        if stale_pending > 0 or stuck_processing > 0:
            self.stdout.write(
                self.style.WARNING(
                    "\n  ⚠ Outbox has stale/stuck rows. "
                    "Check that the Celery beat schedule includes "
                    "'retry-event-domain-events-outbox'."
                )
            )
        else:
            self.stdout.write(self.style.SUCCESS("\n  ✓ Outbox is healthy."))
