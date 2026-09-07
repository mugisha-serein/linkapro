"""Django AppConfig for the infrastructure.events persistence package.

This app owns all Event-context Django ORM persistence models.
Interface no longer owns these models.
"""

from django.apps import AppConfig


class EventsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "infrastructure.events"
    label = "infra_events"
    verbose_name = "Infrastructure Events"
