class InvalidEventDetails(ValueError):
    """Raised when event details violate domain invariants."""


class EventNotFound(ValueError):
    """Raised when an event cannot be found."""


class EventLocked(InvalidEventDetails):
    """Raised when attempting to modify an event in a terminal status."""
