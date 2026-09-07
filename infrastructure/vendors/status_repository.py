"""Django ORM implementation of status verification persistence."""

from __future__ import annotations

import uuid
from typing import Optional

from django.db import transaction

from domain.vendors.status import (
    AuthoritativeBusinessStatus,
    StatusVerificationCase,
    StatusVerificationCaseStatus,
    StatusVerificationEvidence,
    StatusVerificationOutcome,
)


class DjangoStatusVerificationRepository:
    """Django ORM implementation of StatusVerificationRepository."""

    def get_by_id(self, case_id: uuid.UUID) -> Optional[StatusVerificationCase]:
        from interface.vendors.models import StatusVerificationCase as Model

        try:
            model = Model.objects.get(id=case_id)
            return _model_to_domain(model)
        except Model.DoesNotExist:
            return None

    def get_current_for_business(
        self, business_id: uuid.UUID
    ) -> Optional[StatusVerificationCase]:
        from interface.vendors.models import StatusVerificationCase as Model

        model = Model.objects.filter(
            business_id=business_id,
        ).order_by("-created_at").first()
        if model is None:
            return None
        return _model_to_domain(model)

    def get_latest_verified_for_business(
        self, business_id: uuid.UUID
    ) -> Optional[StatusVerificationEvidence]:
        from interface.vendors.models import StatusVerificationEvidence as EvidenceModel

        evidence = EvidenceModel.objects.filter(
            business_id=business_id,
            outcome=StatusVerificationOutcome.VERIFIED.value,
        ).order_by("-checked_at").first()
        if evidence is None:
            return None
        return _evidence_to_domain(evidence)

    def save(self, case: StatusVerificationCase) -> StatusVerificationCase:
        from interface.vendors.models import StatusVerificationCase as Model

        with transaction.atomic():
            model, _ = Model.objects.update_or_create(
                id=case.id,
                defaults={
                    "business_id": case.business_id,
                    "registration_identifier": case.registration_identifier,
                    "status": case.status.value,
                    "attempt_number": case.attempt_number,
                    "submitted_at": case.submitted_at,
                    "completed_at": case.completed_at,
                    "metadata": case.metadata or {},
                },
            )

            if case.evidence is not None:
                from interface.vendors.models import StatusVerificationEvidence as EvidenceModel
                EvidenceModel.objects.update_or_create(
                    id=case.evidence.id,
                    defaults={
                        "verification_case_id": case.evidence.verification_case_id,
                        "business_id": case.evidence.business_id,
                        "provider": case.evidence.provider,
                        "provider_reference": case.evidence.provider_reference,
                        "request_reference": case.evidence.request_reference,
                        "checked_at": case.evidence.checked_at,
                        "outcome": case.evidence.outcome.value,
                        "authoritative_status": case.evidence.authoritative_status.value
                        if case.evidence.authoritative_status
                        else None,
                        "registration_identifier": case.evidence.registration_identifier,
                        "legal_name": case.evidence.legal_name,
                        "response_hash": case.evidence.response_hash,
                        "adapter_name": case.evidence.adapter_name,
                        "adapter_version": case.evidence.adapter_version,
                        "status_policy_version": case.evidence.status_policy_version,
                        "error_code": case.evidence.error_code,
                        "error_message": case.evidence.error_message,
                        "metadata": case.evidence.metadata,
                    },
                )

        return case


class DjangoStatusEvidenceWriter:
    def save(self, evidence: StatusVerificationEvidence) -> None:
        from interface.vendors.models import StatusVerificationEvidence as Model

        Model.objects.update_or_create(
            id=evidence.id,
            defaults={
                "verification_case_id": evidence.verification_case_id,
                "business_id": evidence.business_id,
                "provider": evidence.provider,
                "provider_reference": evidence.provider_reference,
                "request_reference": evidence.request_reference,
                "checked_at": evidence.checked_at,
                "outcome": evidence.outcome.value,
                "authoritative_status": evidence.authoritative_status.value
                if evidence.authoritative_status
                else None,
                "registration_identifier": evidence.registration_identifier,
                "legal_name": evidence.legal_name,
                "response_hash": evidence.response_hash,
                "adapter_name": evidence.adapter_name,
                "adapter_version": evidence.adapter_version,
                "status_policy_version": evidence.status_policy_version,
                "error_code": evidence.error_code,
                "error_message": evidence.error_message,
                "metadata": evidence.metadata,
            },
        )


class DjangoStatusChangeWriter:
    def save(self, record) -> None:
        from interface.vendors.models import StatusChangeRecord as Model

        Model.objects.update_or_create(
            id=record.id,
            defaults={
                "business_id": record.business_id,
                "old_status": record.old_status.value if record.old_status else None,
                "new_status": record.new_status.value,
                "evidence_id": record.evidence_id,
                "verification_case_id": record.verification_case_id,
                "checked_at": record.checked_at,
                "policy_version": record.policy_version,
                "changed_by": record.changed_by,
            },
        )


class DjangoBusinessRegistrationIdentityLoader:
    """Load the trusted registration identity for a business."""

    def load(self, business_id: uuid.UUID) -> dict | None:
        from interface.vendors.models import VendorProfile

        try:
            model = VendorProfile.objects.get(id=business_id)
            return {
                "id": str(model.id),
                "business_name": model.business_name,
                "registration_identifier": getattr(model, "registration_identifier", None),
                "legal_name": getattr(model, "legal_name", None),
            }
        except VendorProfile.DoesNotExist:
            return None


class DjangoBusinessStatusProjectionUpdater:
    """Update the current status projection on the business profile."""

    def update_status(
        self,
        business_id: uuid.UUID,
        status: AuthoritativeBusinessStatus | None,
        evidence_id: uuid.UUID,
        checked_at=None,
    ) -> None:
        from interface.vendors.models import VendorProfile

        try:
            model = VendorProfile.objects.get(id=business_id)
            model.current_registration_status = status.value if status else None
            model.status_verified_at = checked_at
            model.status_evidence_id = evidence_id
            model.save()
        except VendorProfile.DoesNotExist:
            pass


def _model_to_domain(model) -> StatusVerificationCase:
    evidence = None
    if hasattr(model, "status_evidence"):
        ev = model.status_evidence
        evidence = StatusVerificationEvidence(
            id=ev.id,
            verification_case_id=ev.verification_case_id,
            business_id=ev.business_id,
            provider=ev.provider,
            provider_reference=ev.provider_reference or "",
            request_reference=ev.request_reference or "",
            checked_at=ev.checked_at,
            outcome=StatusVerificationOutcome(ev.outcome),
            authoritative_status=AuthoritativeBusinessStatus(ev.authoritative_status)
            if ev.authoritative_status
            else None,
            registration_identifier=ev.registration_identifier,
            legal_name=ev.legal_name,
            response_hash=ev.response_hash or "",
            adapter_name=ev.adapter_name or "",
            adapter_version=ev.adapter_version or "",
            status_policy_version=ev.status_policy_version or "",
            error_code=ev.error_code,
            error_message=ev.error_message,
            metadata=ev.metadata,
            created_at=ev.created_at,
        )

    return StatusVerificationCase(
        id=model.id,
        business_id=model.business_id,
        registration_identifier=model.registration_identifier or "",
        status=StatusVerificationCaseStatus(model.status),
        evidence=evidence,
        attempt_number=model.attempt_number,
        submitted_at=model.submitted_at,
        completed_at=model.completed_at,
        metadata=model.metadata,
        created_at=model.created_at,
        updated_at=model.updated_at,
    )


def _evidence_to_domain(model) -> StatusVerificationEvidence:
    return StatusVerificationEvidence(
        id=model.id,
        verification_case_id=model.verification_case_id,
        business_id=model.business_id,
        provider=model.provider,
        provider_reference=model.provider_reference or "",
        request_reference=model.request_reference or "",
        checked_at=model.checked_at,
        outcome=StatusVerificationOutcome(model.outcome),
        authoritative_status=AuthoritativeBusinessStatus(model.authoritative_status)
        if model.authoritative_status
        else None,
        registration_identifier=model.registration_identifier,
        legal_name=model.legal_name,
        response_hash=model.response_hash or "",
        adapter_name=model.adapter_name or "",
        adapter_version=model.adapter_version or "",
        status_policy_version=model.status_policy_version or "",
        error_code=model.error_code,
        error_message=model.error_message,
        metadata=model.metadata,
        created_at=model.created_at,
    )
