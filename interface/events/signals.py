from django.conf import settings as django_settings
from django.db.models.signals import post_save
from django.dispatch import receiver

from interface.events.models import Event
from interface.events.workspace_service import generate_event_workspace
from interface.events.workspace_template_registry import registry


@receiver(post_save, sender=Event)
def create_workspace_on_event_create(sender, instance: Event, created: bool, **kwargs):
    if not created:
        return
    default_country = getattr(django_settings, "DEFAULT_EVENT_COUNTRY", "Rwanda")
    if not registry.has_generator(
        instance.event_type, instance.country or default_country
    ):
        return
    generate_event_workspace(instance)
