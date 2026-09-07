"""Document repository — Django ORM implementation of IDocumentRepository.

This repository maps between the domain Document aggregate and the
CanonicalDocument ORM model.  It contains NO business logic.
"""

from __future__ import annotations

import uuid

from django.core.exceptions import ObjectDoesNotExist
from django.db import transaction

from domain.documents.document import Document
from domain.documents.document_repository import IDocumentRepository
from domain.documents.document_status import DocumentStatus
from domain.documents.document_type import DocumentType
from domain.documents.hash_value import SHA256Hash

from interface.documents.models import CanonicalDocument


class DjangoDocumentRepository(IDocumentRepository):
    """Django ORM implementation of the Document repository port."""

    def get_by_id(self, document_id: uuid.UUID) -> Document | None:
        try:
            obj = CanonicalDocument.objects.get(id=document_id)
            return self._to_domain(obj)
        except ObjectDoesNotExist:
            return None

    def get_by_id_for_update(self, document_id: uuid.UUID) -> Document | None:
        """Return a document locked with SELECT FOR UPDATE, or None.

        The caller MUST hold an open database transaction (typically
        via Django's transaction.atomic()).  The lock is held until
        the transaction commits or rolls back.
        """
        try:
            obj = (
                CanonicalDocument.objects
                .select_for_update()
                .get(id=document_id)
            )
            return self._to_domain(obj)
        except ObjectDoesNotExist:
            return None

    def get_by_owner(self, owner_id: uuid.UUID) -> list[Document]:
        objs = CanonicalDocument.objects.filter(
            owner_id=owner_id
        ).order_by("-created_at")
        return [self._to_domain(obj) for obj in objs]

    def save(self, document: Document) -> Document:
        try:
            obj = CanonicalDocument.objects.get(id=document.id)
        except CanonicalDocument.DoesNotExist:
            obj = CanonicalDocument(id=document.id)

        obj.owner_id = document.owner_id
        obj.document_type = document.document_type.value
        obj.original_filename = document.original_filename
        obj.mime_type = document.mime_type
        obj.file_size = document.file_size
        obj.storage_reference = document.storage_reference
        obj.sha256 = document.sha256.value
        obj.status = document.status.value
        obj.failure_reason = document.failure_reason
        obj.processing_job_id = document.processing_job_id
        obj.processing_started_at = document.processing_started_at
        obj.extracted_at = document.extracted_at
        obj.current_processing_run_id = document.current_processing_run_id
        obj.save()
        return self._to_domain(obj)

    def exists_by_hash(self, owner_id: uuid.UUID, sha256: str) -> bool:
        return CanonicalDocument.objects.filter(
            owner_id=owner_id, sha256=sha256
        ).exists()

    def _to_domain(self, obj: CanonicalDocument) -> Document:
        return Document(
            id=obj.id,
            owner_id=obj.owner_id,
            document_type=DocumentType(obj.document_type),
            original_filename=obj.original_filename,
            mime_type=obj.mime_type,
            file_size=obj.file_size,
            storage_reference=obj.storage_reference,
            sha256=SHA256Hash(obj.sha256),
            status=DocumentStatus(obj.status),
            failure_reason=obj.failure_reason,
            processing_job_id=obj.processing_job_id,
            processing_started_at=obj.processing_started_at,
            extracted_at=obj.extracted_at,
            current_processing_run_id=obj.current_processing_run_id,
            created_at=obj.created_at,
            updated_at=obj.updated_at,
        )
