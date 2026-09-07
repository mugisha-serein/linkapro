"""Django ORM implementation of VerificationCase and evidence persistence."""

from __future__ import annotations

import uuid
from typing import Optional

from django.db import transaction

from domain.documents.verification import (
    RDBVerificationCase,
    RDBVerificationCaseStatus,
    RDBVerificationEvidence,
    RDBVerificationOutcome,
)


class DjangoVerificationCaseRepository:
    """Django ORM implementation of VerificationCaseRepository."""

    def get_by_id(self, verification_case_id: uuid.UUID) -> Optional[RDBVerificationCase]:
        from interface.documents.models import VerificationCase as Model

        try:
            model = Model.objects.get(id=verification_case_id)
            return _model_to_domain(model)
        except Model.DoesNotExist:
            return None

    def get_current_for_document(
        self, document_id: uuid.UUID
    ) -> Optional[RDBVerificationCase]:
        from interface.documents.models import VerificationCase as Model

        ACTIVE_STATUSES = [
            RDBVerificationCaseStatus.PENDING.value,
            RDBVerificationCaseStatus.SUBMITTED.value,
            RDBVerificationCaseStatus.PROCESSING.value,
        ]
        # Get the most recent case — either active or latest completed
        model = Model.objects.filter(
            document_id=document_id,
        ).order_by("-created_at").first()
        if model is None:
            return None
        return _model_to_domain(model)

    def get_by_id_for_update(
        self, verification_case_id: uuid.UUID
    ) -> Optional[RDBVerificationCase]:
        from interface.documents.models import VerificationCase as Model

        try:
            model = Model.objects.select_for_update().get(
                id=verification_case_id
            )
            return _model_to_domain(model)
        except Model.DoesNotExist:
            return None

    def save(self, case: RDBVerificationCase) -> RDBVerificationCase:
        from interface.documents.models import VerificationCase as Model

        with transaction.atomic():
            model, _ = Model.objects.update_or_create(
                id=case.id,
                defaults={
                    "document_id": case.document_id,
                    "review_case_id": case.review_case_id,
                    "validation_run_id": case.validation_run_id,
                    "extraction_run_id": case.extraction_run_id,
                    "resolved_candidate_id": case.resolved_candidate_id,
                    "status": case.status.value,
                    "submitted_at": case.submitted_at,
                    "completed_at": case.completed_at,
                    "metadata": case.metadata or {},
                },
            )

            # Persist evidence if present
            if case.evidence is not None:
                from interface.documents.models import VerificationEvidence as EvidenceModel
                EvidenceModel.objects.update_or_create(
                    id=case.evidence.id,
                    defaults={
                        "verification_case_id": case.evidence.verification_case_id,
                        "provider": case.evidence.provider,
                        "provider_reference": case.evidence.provider_reference,
                        "request_reference": case.evidence.request_reference,
                        "verification_timestamp": case.evidence.verification_timestamp,
                        "outcome": case.evidence.outcome.value,
                        "matched_registration_identifier": case.evidence.matched_registration_identifier,
                        "matched_legal_name": case.evidence.matched_legal_name,
                        "response_hash": case.evidence.response_hash,
                        "response_snapshot_reference": case.evidence.response_snapshot_reference,
                        "adapter_name": case.evidence.adapter_name,
                        "adapter_version": case.evidence.adapter_version,
                        "verification_policy_version": case.evidence.verification_policy_version,
                        "error_code": case.evidence.error_code,
                        "error_message": case.evidence.error_message,
                        "metadata": case.evidence.metadata,
                    },
                )

        return case


class DjangoVerificationEvidenceWriter:
    """Django ORM implementation of VerificationEvidenceWriter."""

    def save(self, evidence: RDBVerificationEvidence) -> None:
        from interface.documents.models import VerificationEvidence as Model

        Model.objects.update_or_create(
            id=evidence.id,
            defaults={
                "verification_case_id": evidence.verification_case_id,
                "provider": evidence.provider,
                "provider_reference": evidence.provider_reference,
                "request_reference": evidence.request_reference,
                "verification_timestamp": evidence.verification_timestamp,
                "outcome": evidence.outcome.value,
                "matched_registration_identifier": evidence.matched_registration_identifier,
                "matched_legal_name": evidence.matched_legal_name,
                "response_hash": evidence.response_hash,
                "response_snapshot_reference": evidence.response_snapshot_reference,
                "adapter_name": evidence.adapter_name,
                "adapter_version": evidence.adapter_version,
                "verification_policy_version": evidence.verification_policy_version,
                "error_code": evidence.error_code,
                "error_message": evidence.error_message,
                "metadata": evidence.metadata,
            },
        )


class DjangoResolvedCandidateForVerificationLoader:
    """Load resolved candidate data for verification purposes."""

    def load(self, review_case_id: uuid.UUID) -> dict | None:
        from interface.documents.models import ResolvedRDBCandidate

        try:
            candidate = ResolvedRDBCandidate.objects.get(
                review_case_id=review_case_id
            )
            return {
                "id": str(candidate.id),
                "certificate_family": candidate.certificate_family,
                "legal_name": candidate.legal_name,
                "registration_identifier": candidate.registration_identifier,
                "registration_date": candidate.registration_date,
                "issue_date": candidate.issue_date,
                "business_name": candidate.business_name,
                "category": candidate.category,
                "legal_form": candidate.legal_form,
                "registered_address": candidate.registered_address,
                "phone": candidate.phone,
                "email": candidate.email,
                "responsible_person": candidate.responsible_person,
                "parent_company": candidate.parent_company,
                "business_activities": candidate.business_activities,
                "validation_run_id": uuid.uuid4(),  # placeholder
                "extraction_run_id": uuid.uuid4(),  # placeholder
            }
        except ResolvedRDBCandidate.DoesNotExist:
            return None


def _model_to_domain(model) -> RDBVerificationCase:
    """Convert a Django model to domain VerificationCase."""
    evidence = None
    if hasattr(model, "evidence_record"):
        ev = model.evidence_record
        evidence = RDBVerificationEvidence(
            id=ev.id,
            verification_case_id=ev.verification_case_id,
            provider=ev.provider,
            provider_reference=ev.provider_reference or "",
            request_reference=ev.request_reference or "",
            verification_timestamp=ev.verification_timestamp,
            outcome=RDBVerificationOutcome(ev.outcome),
            matched_registration_identifier=ev.matched_registration_identifier,
            matched_legal_name=ev.matched_legal_name,
            response_hash=ev.response_hash or "",
            response_snapshot_reference=ev.response_snapshot_reference or "",
            adapter_name=ev.adapter_name or "",
            adapter_version=ev.adapter_version or "",
            verification_policy_version=ev.verification_policy_version or "",
            error_code=ev.error_code,
            error_message=ev.error_message,
            metadata=ev.metadata,
            created_at=ev.created_at,
        )

    return RDBVerificationCase(
        id=model.id,
        document_id=model.document_id,
        review_case_id=model.review_case_id,
        validation_run_id=model.validation_run_id,
        extraction_run_id=model.extraction_run_id,
        resolved_candidate_id=model.resolved_candidate_id,
        status=RDBVerificationCaseStatus(model.status),
        submitted_at=model.submitted_at,
        completed_at=model.completed_at,
        evidence=evidence,
        metadata=model.metadata,
        created_at=model.created_at,
        updated_at=model.updated_at,
    )
