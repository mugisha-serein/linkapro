"""Domain exceptions for the Event aggregate.

Every exception maps to a specific invariant violation. The application and
interface layers should catch these to produce appropriate user-facing errors.
"""


class InvalidEventDetails(ValueError):
    """Raised when event details violate domain invariants."""


class EventNotFound(ValueError):
    """Raised when an event cannot be found."""


class InvalidEventType(InvalidEventDetails):
    """Raised when an event type is not in the approved set."""


class InvalidEventState(InvalidEventDetails):
    """Raised when an operation is invalid for the current event state."""


class EventAlreadyDeleted(InvalidEventState):
    """Raised when attempting to soft-delete an already-deleted event."""


class EventNotDeleted(InvalidEventState):
    """Raised when attempting to restore an event that is not deleted."""


class InvalidStatusTransition(InvalidEventDetails):
    """Raised when a lifecycle status transition is not allowed."""


class UnauthorizedMutation(InvalidEventDetails):
    """Raised when a security-sensitive field is mutated outside allowed channels."""


class EventInTerminalState(InvalidEventDetails):
    """Raised when attempting to mutate an event in a terminal (archived/cancelled) state."""


class InvalidEventDate(InvalidEventDetails):
    """Raised when an event date violates the business rule (e.g. in the past)."""
