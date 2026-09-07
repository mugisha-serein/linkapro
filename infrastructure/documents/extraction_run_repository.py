"""ExtractionRun repository — Django ORM implementation."""

from __future__ import annotations

import uuid
from django.core.exceptions import ObjectDoesNotExist
from domain.documents.rdb_extraction import ExtractionRun, ExtractionRunStatus
from domain.documents.rdb_certificate import RDBCertificateFamily
from interface.documents.models import ExtractionRun as ExtractionRunModel


class DjangoExtractionRunRepository:
    """Django ORM implementation of ExtractionRun persistence."""

    def get_by_id(self, run_id: uuid.UUID) -> ExtractionRun | None:
        try:
            obj = ExtractionRunModel.objects.get(id=run_id)
            return self._to_domain(obj)
        except ObjectDoesNotExist:
            return None

    def get_by_document_and_run_id(
        self, document_id: uuid.UUID, run_id: uuid.UUID
    ) -> ExtractionRun | None:
        try:
            obj = ExtractionRunModel.objects.get(id=run_id, document_id=document_id)
            return self._to_domain(obj)
        except ObjectDoesNotExist:
            return None

    def save(self, run: ExtractionRun) -> ExtractionRun:
        try:
            obj = ExtractionRunModel.objects.get(id=run.id)
        except ExtractionRunModel.DoesNotExist:
            obj = ExtractionRunModel(id=run.id)

        obj.document_id = run.document_id
        obj.processing_run_id = run.processing_run_id
        obj.certificate_family = (
            run.certificate_family.value if run.certificate_family else None
        )
        obj.classification_confidence = run.classification_confidence
        obj.extractor_name = run.extractor_name
        obj.extractor_version = run.extractor_version
        obj.status = run.status.value
        obj.error_code = run.error_code
        obj.error_message = run.error_message
        obj.metadata = run.metadata or {}
        obj.started_at = run.started_at
        obj.completed_at = run.completed_at
        obj.save()
        return self._to_domain(obj)

    def exists_completed_for_document(
        self, document_id: uuid.UUID, run_id: uuid.UUID
    ) -> bool:
        return ExtractionRunModel.objects.filter(
            id=run_id,
            document_id=document_id,
            status=ExtractionRunStatus.COMPLETED.value,
        ).exists()

    def _to_domain(self, obj: ExtractionRunModel) -> ExtractionRun:
        family = None
        if obj.certificate_family:
            family = RDBCertificateFamily(obj.certificate_family)
        return ExtractionRun(
            id=obj.id,
            document_id=obj.document_id,
            processing_run_id=obj.processing_run_id,
            certificate_family=family,
            classification_confidence=obj.classification_confidence,
            extractor_name=obj.extractor_name,
            extractor_version=obj.extractor_version,
            status=ExtractionRunStatus(obj.status),
            error_code=obj.error_code,
            error_message=obj.error_message,
            metadata=obj.metadata,
            started_at=obj.started_at,
            completed_at=obj.completed_at,
            created_at=obj.created_at,
            updated_at=obj.updated_at,
        )
