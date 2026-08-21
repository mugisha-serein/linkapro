"""Domain events raised by the workspace aggregate."""


class StageStatusChanged:
    """Raised when a workspace stage status transitions."""

    def __init__(self, event_id, stage_id, old_status, new_status, changed_by=None):
        self.event_id = event_id
        self.stage_id = stage_id
        self.old_status = old_status
        self.new_status = new_status
        self.changed_by = changed_by


class TaskStatusChanged:
    """Raised when a workspace task status transitions."""

    def __init__(self, event_id, task_id, old_status, new_status, changed_by=None):
        self.event_id = event_id
        self.task_id = task_id
        self.old_status = old_status
        self.new_status = new_status
        self.changed_by = changed_by


class TaskAssigned:
    """Raised when a task is assigned to a user."""

    def __init__(self, event_id, task_id, assigned_to):
        self.event_id = event_id
        self.task_id = task_id
        self.assigned_to = assigned_to


class BudgetItemStatusChanged:
    """Raised when a budget item status transitions."""

    def __init__(self, event_id, item_id, old_status, new_status, changed_by=None):
        self.event_id = event_id
        self.item_id = item_id
        self.old_status = old_status
        self.new_status = new_status
        self.changed_by = changed_by


class VendorRequirementStatusChanged:
    """Raised when a vendor requirement status transitions."""

    def __init__(
        self, event_id, requirement_id, old_status, new_status, changed_by=None
    ):
        self.event_id = event_id
        self.requirement_id = requirement_id
        self.old_status = old_status
        self.new_status = new_status
        self.changed_by = changed_by


class TimelineItemCompleted:
    """Raised when a timeline item is marked completed."""

    def __init__(self, event_id, item_id):
        self.event_id = event_id
        self.item_id = item_id


class WorkspaceMigrated:
    """Raised when a workspace is upgraded to a new template version."""

    def __init__(self, event_id, from_version, to_version, changes):
        self.event_id = event_id
        self.from_version = from_version
        self.to_version = to_version
        self.changes = changes
