import uuid
from abc import ABC, abstractmethod
from datetime import date

from .entities import AuditLog, ContentFlag, ContentType, PlatformMetric


class IAuditLogRepository(ABC):
    @abstractmethod
    def save(self, log: AuditLog) -> AuditLog: ...
    @abstractmethod
    def list_by_admin(
        self, admin_id: uuid.UUID, limit: int = 100
    ) -> list[AuditLog]: ...
    @abstractmethod
    def list_by_target(
        self, target_type: str, target_id: uuid.UUID
    ) -> list[AuditLog]: ...


class IContentFlagRepository(ABC):
    @abstractmethod
    def get_by_id(self, flag_id: uuid.UUID) -> ContentFlag | None: ...
    @abstractmethod
    def list_pending(self) -> list[ContentFlag]: ...
    @abstractmethod
    def list_by_content(
        self, content_type: ContentType, content_id: uuid.UUID
    ) -> list[ContentFlag]: ...
    @abstractmethod
    def save(self, flag: ContentFlag) -> ContentFlag: ...


class IPlatformMetricRepository(ABC):
    @abstractmethod
    def get_for_date(self, date: date) -> PlatformMetric | None: ...
    @abstractmethod
    def get_latest(self) -> PlatformMetric | None: ...
    @abstractmethod
    def save(self, metric: PlatformMetric) -> PlatformMetric: ...
    @abstractmethod
    def generate_current_metrics(self) -> PlatformMetric: ...
