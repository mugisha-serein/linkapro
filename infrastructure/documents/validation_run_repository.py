"""ValidationRun repository — Django ORM implementation."""

from __future__ import annotations

import uuid
from django.core.exceptions import ObjectDoesNotExist
from domain.documents.rdb_validation import (
    ValidationOutcome,
    ValidationRun,
    ValidationRunStatus,
)
from interface.documents.models import ValidationRun as ValidationRunModel


class DjangoValidationRunRepository:
    """Django ORM implementation of ValidationRun persistence."""

    def get_by_id(self, run_id: uuid.UUID) -> ValidationRun | None:
        try:
            obj = ValidationRunModel.objects.get(id=run_id)
            return self._to_domain(obj)
        except ObjectDoesNotExist:
            return None

    def get_by_document_and_run_id(
        self, document_id: uuid.UUID, run_id: uuid.UUID
    ) -> ValidationRun | None:
        try:
            obj = ValidationRunModel.objects.get(id=run_id, document_id=document_id)
            return self._to_domain(obj)
        except ObjectDoesNotExist:
            return None

    def save(self, run: ValidationRun) -> ValidationRun:
        try:
            obj = ValidationRunModel.objects.get(id=run.id)
        except ValidationRunModel.DoesNotExist:
            obj = ValidationRunModel(id=run.id)

        obj.document_id = run.document_id
        obj.extraction_run_id = run.extraction_run_id
        obj.status = run.status.value
        obj.validator_name = run.validator_name
        obj.validator_version = run.validator_version
        obj.overall_result = run.overall_result.value if run.overall_result else None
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
        return ValidationRunModel.objects.filter(
            id=run_id,
            document_id=document_id,
            status=ValidationRunStatus.COMPLETED.value,
        ).exists()

    def _to_domain(self, obj: ValidationRunModel) -> ValidationRun:
        overall = None
        if obj.overall_result:
            overall = ValidationOutcome(obj.overall_result)
        return ValidationRun(
            id=obj.id,
            document_id=obj.document_id,
            extraction_run_id=obj.extraction_run_id,
            status=ValidationRunStatus(obj.status),
            validator_name=obj.validator_name,
            validator_version=obj.validator_version,
            overall_result=overall,
            error_code=obj.error_code,
            error_message=obj.error_message,
            metadata=obj.metadata,
            started_at=obj.started_at,
            completed_at=obj.completed_at,
            created_at=obj.created_at,
            updated_at=obj.updated_at,
        )
