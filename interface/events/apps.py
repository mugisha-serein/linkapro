from django.apps import AppConfig


class EventsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "interface.events"
    label = "events"

    def ready(self):
        # Register template generators into the Infrastructure registry.
        # This is the ONLY place where Interface registers into Infrastructure.
        # Infrastructure never imports Interface.
        from infrastructure.events.workspace_generator import register_template_generator

        def _resolve_wedding_rwanda(event):
            """Return the Rwanda wedding template, creating it if necessary."""
            from infrastructure.events.models import EventTemplate
            template = EventTemplate.objects.filter(
                slug="rwanda-wedding-workspace", is_active=True
            ).first()
            if template:
                return template
            # Check if any active template exists for this event_type/country.
            # If so, let the generic DB lookup handle it.
            any_template = EventTemplate.objects.filter(
                event_type=event.event_type,
                country__iexact=event.country,
                is_active=True,
            ).exists()
            if any_template:
                return None
            # No template at all — try to seed the Rwanda wedding template.
            try:
                from interface.events.template_seeders.rwanda_wedding import (
                    ensure_rwanda_wedding_template,
                )
                return ensure_rwanda_wedding_template()
            except Exception:
                return None

        register_template_generator("wedding", "Rwanda", _resolve_wedding_rwanda)
