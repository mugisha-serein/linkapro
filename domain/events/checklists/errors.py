class InvalidChecklistItem(ValueError):
    """Raised when a checklist item violates domain invariants."""


class ChecklistNotFound(ValueError):
    """Raised when a checklist or checklist item cannot be found."""


class InvalidChecklistDueDate(ValueError):
    """Raised when a checklist due date violates domain rules."""


class ChecklistCompletedError(ValueError):
    """Raised when an operation is attempted on a completed checklist."""


class ChecklistNotDeletable(ValueError):
    """Raised when a completed checklist is deleted."""


class ChecklistNotEditable(ValueError):
    """Raised when a completed checklist is edited."""


class InvalidChecklistCategory(ValueError):
    """Raised when an invalid checklist category is provided."""
