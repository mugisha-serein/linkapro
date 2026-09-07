"""Processing run repository — Django ORM implementation of IProcessingRunRepository.

Maps between the domain ProcessingRun aggregate and the
ProcessingRun ORM model.  Contains NO business logic.
"""

from __future__ import annotations

import uuid

from django.core.exceptions import ObjectDoesNotExist

from domain.documents.processing_run import (
    ProcessingRun,
    ProcessingRunStatus,
    ProcessingRunType,
)

from interface.documents.models import ProcessingRun as ProcessingRunModel


class DjangoProcessingRunRepository:
    """Django ORM implementation of the ProcessingRun repository port."""

    def get_by_id(self, run_id: uuid.UUID) -> ProcessingRun | None:
        try:
            obj = ProcessingRunModel.objects.get(id=run_id)
            return self._to_domain(obj)
        except ObjectDoesNotExist:
            return None

    def get_by_document(
        self, document_id: uuid.UUID
    ) -> list[ProcessingRun]:
        objs = ProcessingRunModel.objects.filter(
            document_id=document_id
        ).order_by("-created_at")
        return [self._to_domain(obj) for obj in objs]

    def get_by_document_and_type(
        self, document_id: uuid.UUID, run_type: str
    ) -> list[ProcessingRun]:
        objs = ProcessingRunModel.objects.filter(
            document_id=document_id, run_type=run_type
        ).order_by("-created_at")
        return [self._to_domain(obj) for obj in objs]

    def get_by_document_and_run_id(
        self, document_id: uuid.UUID, run_id: uuid.UUID
    ) -> ProcessingRun | None:
        try:
            obj = ProcessingRunModel.objects.get(
                id=run_id, document_id=document_id
            )
            return self._to_domain(obj)
        except ObjectDoesNotExist:
            return None

    def save(self, run: ProcessingRun) -> ProcessingRun:
        try:
            obj = ProcessingRunModel.objects.get(id=run.id)
        except ProcessingRunModel.DoesNotExist:
            obj = ProcessingRunModel(id=run.id)

        obj.document_id = run.document_id
        obj.run_type = run.run_type.value
        obj.status = run.status.value
        obj.attempt = run.attempt
        obj.extractor_name = run.extractor_name
        obj.extractor_version = run.extractor_version
        obj.language = run.language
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
        return ProcessingRunModel.objects.filter(
            id=run_id,
            document_id=document_id,
            status=ProcessingRunStatus.COMPLETED.value,
        ).exists()

    def _to_domain(self, obj: ProcessingRunModel) -> ProcessingRun:
        return ProcessingRun(
            id=obj.id,
            document_id=obj.document_id,
            run_type=ProcessingRunType(obj.run_type),
            status=ProcessingRunStatus(obj.status),
            attempt=obj.attempt,
            extractor_name=obj.extractor_name,
            extractor_version=obj.extractor_version,
            language=obj.language,
            error_code=obj.error_code,
            error_message=obj.error_message,
            metadata=obj.metadata,
            started_at=obj.started_at,
            completed_at=obj.completed_at,
            created_at=obj.created_at,
            updated_at=obj.updated_at,
        )
