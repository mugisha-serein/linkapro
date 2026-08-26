import uuid
from abc import ABC, abstractmethod
from datetime import date

from domain.events.event.entity import Event


class IEventRepository(ABC):
    @abstractmethod
    def get_by_id(self, event_id: uuid.UUID) -> Event | None: ...

    @abstractmethod
    def list_by_planner(self, planner_id: uuid.UUID) -> list[Event]: ...

    @abstractmethod
    def list_active_due_events(self, due_date: date) -> list[Event]: ...

    @abstractmethod
    def save(self, event: Event) -> Event: ...
