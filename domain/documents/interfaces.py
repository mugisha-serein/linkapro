import uuid
from abc import ABC, abstractmethod

from .entities import ExportJob


class IExportJobRepository(ABC):
    @abstractmethod
    def get_by_id(self, job_id: uuid.UUID) -> ExportJob | None: ...
    @abstractmethod
    def list_by_user(self, user_id: uuid.UUID) -> list[ExportJob]: ...
    @abstractmethod
    def list_by_event(self, event_id: uuid.UUID) -> list[ExportJob]: ...
    @abstractmethod
    def save(self, job: ExportJob) -> ExportJob: ...
