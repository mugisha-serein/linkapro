"""Release Interface model ownership — no-op database migration.

Interface models have been converted to thin re-exports of
infrastructure.events.models.  This migration removes the model
state from the ``events`` app without touching the database.
"""

from django.db import migrations
from django.db.migrations.operations import SeparateDatabaseAndState


class Migration(migrations.Migration):

    dependencies = [
        ("events", "0031_collaboratorinvitation_events_coll_event_i_108a16_idx_and_more"),
    ]

    operations = [
        SeparateDatabaseAndState(
            state_operations=[
                migrations.DeleteModel(name="BudgetLine"),
                migrations.DeleteModel(name="Checklist"),
                migrations.DeleteModel(name="ChecklistItem"),
                migrations.DeleteModel(name="ChecklistReminder"),
                migrations.DeleteModel(name="CollaboratorInvitation"),
                migrations.DeleteModel(name="Event"),
                migrations.DeleteModel(name="EventActivityLog"),
                migrations.DeleteModel(name="EventBudgetItem"),
                migrations.DeleteModel(name="EventBudgetItemTemplate"),
                migrations.DeleteModel(name="EventCollaborator"),
                migrations.DeleteModel(name="EventDocument"),
                migrations.DeleteModel(name="EventDomainEventOutbox"),
                migrations.DeleteModel(name="EventQuestionAnswer"),
                migrations.DeleteModel(name="EventQuestionTemplate"),
                migrations.DeleteModel(name="EventStage"),
                migrations.DeleteModel(name="EventStageTemplate"),
                migrations.DeleteModel(name="EventTask"),
                migrations.DeleteModel(name="EventTaskTemplate"),
                migrations.DeleteModel(name="EventTemplate"),
                migrations.DeleteModel(name="EventTimelineItem"),
                migrations.DeleteModel(name="EventTypeConfig"),
                migrations.DeleteModel(name="EventVendorAssignment"),
                migrations.DeleteModel(name="EventVendorRequirement"),
                migrations.DeleteModel(name="EventVendorRequirementTemplate"),
                migrations.DeleteModel(name="GuestEntry"),
                migrations.DeleteModel(name="GuestInvitation"),
                migrations.DeleteModel(name="NotificationPreference"),
                migrations.DeleteModel(name="TimelineBlock"),
            ],
            database_operations=[],
        ),
    ]
