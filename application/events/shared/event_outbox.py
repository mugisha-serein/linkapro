"""Event outbox port for the event planning domain."""

from typing import Protocol


class EventOutbox(Protocol):
    """Durably record a domain event for later publication.

    Implementations insert the event into an outbox table inside the
    current transaction and schedule an async task to process it after
    commit.
    """

    def dispatch(self, event) -> None: ...
