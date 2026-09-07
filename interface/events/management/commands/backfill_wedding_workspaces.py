from django.core.management.base import BaseCommand, CommandError

from interface.events.models import Event
from interface.events.services import _get_workspace_generator


class Command(BaseCommand):
    help = "Generate missing Rwanda wedding workspaces for existing events."

    def handle(self, *args, **options):
        generated = 0
        skipped = 0
        failed = 0
        events = Event.objects.filter(
            event_type="wedding", country__iexact="Rwanda"
        ).order_by("created_at")

        workspace_gen = _get_workspace_generator()

        for event in events:
            if event.workspace_stages.exists():
                skipped += 1
                continue
            try:
                workspace_gen.generate_for_event(event.id)
            except Exception as exc:  # noqa: BLE001 - deliberate boundary catch
                failed += 1
                self.stderr.write(self.style.ERROR(f"Failed {event.id}: {exc}"))
                continue
            # Check if stages were actually generated
            if event.workspace_stages.exists():
                generated += 1
            else:
                skipped += 1

        summary = {"generated": generated, "skipped": skipped, "failed": failed}
        self.stdout.write(
            self.style.SUCCESS(
                ", ".join(f"{key}={value}" for key, value in summary.items())
            )
        )
        if failed:
            raise CommandError(f"Failed to backfill {failed} wedding workspace(s).")
