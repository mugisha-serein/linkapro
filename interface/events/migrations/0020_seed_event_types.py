"""Seed the default event types into EventTypeConfig.

These were previously hardcoded in Event.EventType choices.
The 'other' type is intentionally excluded per product requirements.
"""

from django.db import migrations

DEFAULT_TYPES = [
    {
        "code": "wedding",
        "label": "Wedding",
        "description": "Wedding planning and coordination",
    },
    {
        "code": "travel",
        "label": "Travel",
        "description": "Travel and trip planning",
    },
    {
        "code": "corporate",
        "label": "Corporate",
        "description": "Corporate events and conferences",
    },
]


def seed_event_types(apps, schema_editor):
    EventTypeConfig = apps.get_model("events", "EventTypeConfig")
    for type_data in DEFAULT_TYPES:
        EventTypeConfig.objects.get_or_create(
            code=type_data["code"],
            defaults={
                "label": type_data["label"],
                "description": type_data["description"],
                "is_active": True,
            },
        )


def reverse_seed(apps, schema_editor):
    EventTypeConfig = apps.get_model("events", "EventTypeConfig")
    codes = [t["code"] for t in DEFAULT_TYPES]
    EventTypeConfig.objects.filter(code__in=codes).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("events", "0019_add_eventtypeconfig"),
    ]

    operations = [
        migrations.RunPython(seed_event_types, reverse_seed),
    ]
