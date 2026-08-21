"""Errors for the workspace aggregate."""


class WorkspaceError(Exception):
    """Base error for workspace operations."""


class StageNotFoundError(WorkspaceError):
    """Raised when a workspace stage is not found."""


class TaskNotFoundError(WorkspaceError):
    """Raised when a workspace task is not found."""


class BudgetItemNotFoundError(WorkspaceError):
    """Raised when a workspace budget item is not found."""


class VendorRequirementNotFoundError(WorkspaceError):
    """Raised when a workspace vendor requirement is not found."""


class QuestionNotFoundError(WorkspaceError):
    """Raised when a workspace question/answer is not found."""


class TimelineItemNotFoundError(WorkspaceError):
    """Raised when a workspace timeline item is not found."""


class DocumentNotFoundError(WorkspaceError):
    """Raised when a workspace document is not found."""


class InvalidStatusTransition(WorkspaceError):
    """Raised when a status transition is not allowed."""


class ConcurrencyConflict(WorkspaceError):
    """Raised when an optimistic locking version conflict is detected."""


class InvalidDocumentURL(WorkspaceError):
    """Raised when a document URL uses a disallowed scheme or host."""
