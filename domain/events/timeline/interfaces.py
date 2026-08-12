import uuid
from abc import ABC, abstractmethod

from domain.events.timeline.entity import TimelineBlock


class ITimelineBlockRepository(ABC):
    @abstractmethod
    def get_by_id(self, block_id: uuid.UUID) -> TimelineBlock | None: ...

    @abstractmethod
    def list_by_event(self, event_id: uuid.UUID) -> list[TimelineBlock]: ...

    @abstractmethod
    def save(self, block: TimelineBlock) -> TimelineBlock: ...

    @abstractmethod
    def delete(self, block_id: uuid.UUID) -> None: ...
