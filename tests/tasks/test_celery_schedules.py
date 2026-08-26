"""Verify that checklist celery beat schedules are registered and correctly configured."""


def test_overdue_checklist_schedule_registered():
    """The detect-overdue-checklists task must be registered in celery beat."""
    import os
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "interface.settings.test")

    from tasks.celery import app

    schedule = app.conf.beat_schedule
    assert "detect-overdue-checklists" in schedule
    entry = schedule["detect-overdue-checklists"]
    assert entry["task"] == "tasks.checklist_overdue.detect_overdue_checklists"


def test_checklist_reminder_schedule_registered():
    """The schedule-checklist-reminders task must be registered in celery beat."""
    import os
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "interface.settings.test")

    from tasks.celery import app

    schedule = app.conf.beat_schedule
    assert "schedule-checklist-reminders" in schedule
    entry = schedule["schedule-checklist-reminders"]
    assert entry["task"] == "tasks.checklist_reminders.schedule_checklist_reminders"
