from dataclasses import dataclass, field


@dataclass
class AggregateRoot:
    """Base class for all event-domain aggregates.

    Provides domain event collection. Each aggregate records domain events
    during business operations. The application layer calls ``pull_events()``
    after persisting changes to dispatch events to subscribers.

    Design notes:
    - Events are appended during construction (hydration) and business operations.
    - ``pull_events()`` returns a copy and clears the internal queue.
    - The returned list is a shallow copy — events themselves must be frozen
      dataclasses to prevent accidental mutation.
    """

    _events: list[object] = field(default_factory=list, init=False, repr=False)

    def _record_event(self, event: object) -> None:
        """Record a domain event for later dispatch.

        This is an internal API — only domain operations should call it.
        """
        self._events.append(event)

    def pull_events(self) -> list[object]:
        """Return pending domain events and clear the internal queue.

        Returns a shallow copy so callers cannot mutate the internal list.
        """
        events = list(self._events)
        self._events.clear()
        return events

    def _pending_event_count(self) -> int:
        """Return the number of pending domain events (for testing/debugging)."""
        return len(self._events)
