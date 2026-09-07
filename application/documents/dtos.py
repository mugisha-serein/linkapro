import uuid
from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class ExportJobDTO:
    id: uuid.UUID
    event_id: uuid.UUID
    export_type: str
    status: str
    file_url: str | None
    error_message: str | None
    created_at: datetime


@dataclass(frozen=True)
class DocumentDTO:
    """Read-only DTO for the Document aggregate."""

    id: uuid.UUID
    owner_id: uuid.UUID
    document_type: str
    original_filename: str
    mime_type: str
    file_size: int
    storage_reference: str
    sha256: str
    status: str
    failure_reason: str | None
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_domain(cls, doc) -> "DocumentDTO":
        return cls(
            id=doc.id,
            owner_id=doc.owner_id,
            document_type=doc.document_type.value,
            original_filename=doc.original_filename,
            mime_type=doc.mime_type,
            file_size=doc.file_size,
            storage_reference=doc.storage_reference,
            sha256=doc.sha256.value,
            status=doc.status.value,
            failure_reason=doc.failure_reason,
            created_at=doc.created_at,
            updated_at=doc.updated_at,
        )
