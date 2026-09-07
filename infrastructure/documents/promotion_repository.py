"""Django ORM implementation of Promotion persistence and loaders."""

from __future__ import annotations

import uuid
from typing import Optional

from django.db import transaction

from domain.documents.promotion import (
    FieldPromotionRecord,
    Promotion,
    PromotionStatus,
    DataSource,
)


class DjangoPromotionRepository:
    """Django ORM implementation of PromotionRepository."""

    def get_by_id(self, promotion_id: uuid.UUID) -> Optional[Promotion]:
        from interface.documents.models import Promotion as Model

        try:
            model = Model.objects.get(id=promotion_id)
            return _model_to_domain(model)
        except Model.DoesNotExist:
            return None

    def get_by_evidence(self, evidence_id: uuid.UUID) -> Optional[Promotion]:
        from interface.documents.models import Promotion as Model

        model = Model.objects.filter(
            verification_evidence_id=evidence_id
        ).order_by("-created_at").first()
        if model is None:
            return None
        return _model_to_domain(model)

    def get_by_business_and_evidence(
        self, business_id: uuid.UUID, evidence_id: uuid.UUID
    ) -> Optional[Promotion]:
        from interface.documents.models import Promotion as Model

        model = Model.objects.filter(
            business_id=business_id,
            verification_evidence_id=evidence_id,
        ).first()
        if model is None:
            return None
        return _model_to_domain(model)

    def save(self, promotion: Promotion) -> Promotion:
        from interface.documents.models import (
            Promotion as Model,
            FieldPromotionRecord as RecordModel,
        )

        with transaction.atomic():
            model, _ = Model.objects.update_or_create(
                id=promotion.id,
                defaults={
                    "business_id": promotion.business_id,
                    "document_id": promotion.document_id,
                    "verification_case_id": promotion.verification_case_id,
                    "verification_evidence_id": promotion.verification_evidence_id,
                    "resolved_candidate_id": promotion.resolved_candidate_id,
                    "status": promotion.status.value,
                    "policy_version": promotion.policy_version,
                    "promoted_by": promotion.promoted_by,
                    "conflict_details": promotion.conflict_details,
                    "metadata": {},
                },
            )

            # Persist field promotion records (append-only)
            if promotion.field_records:
                existing_count = RecordModel.objects.filter(
                    promotion_id=promotion.id
                ).count()
                if existing_count == 0:
                    record_models = [
                        RecordModel(
                            promotion_id=promotion.id,
                            business_id=promotion.business_id,
                            field_name=r.field_name,
                            old_value=r.old_value,
                            new_value=r.new_value,
                            source=r.source.value,
                            verification_evidence_id=r.verification_evidence_id,
                        )
                        for r in promotion.field_records
                    ]
                    RecordModel.objects.bulk_create(record_models)

        return promotion


class DjangoVerifiedEvidenceLoader:
    """Load VERIFIED evidence for a document."""

    def load_verified(self, document_id: uuid.UUID) -> dict | None:
        from interface.documents.models import VerificationEvidence, VerificationCase

        # Find the most recent COMPLETED verification case for this document
        case = VerificationCase.objects.filter(
            document_id=document_id,
            status="completed",
        ).order_by("-created_at").first()

        if case is None:
            return None

        # Get the evidence
        evidence = VerificationEvidence.objects.filter(
            verification_case_id=case.id,
            outcome="verified",
        ).first()

        if evidence is None:
            return None

        return {
            "id": str(evidence.id),
            "verification_case_id": str(case.id),
            "document_id": str(document_id),
            "outcome": evidence.outcome,
            "provider": evidence.provider,
            "provider_reference": evidence.provider_reference,
            "matched_registration_identifier": evidence.matched_registration_identifier,
            "matched_legal_name": evidence.matched_legal_name,
            "verification_timestamp": evidence.verification_timestamp,
            "resolved_candidate_id": str(case.resolved_candidate_id),
        }


class DjangoBusinessProfileLoader:
    """Load current business profile for comparison."""

    def load(self, business_id: uuid.UUID) -> dict | None:
        try:
            from interface.vendors.models import VendorProfile as Model
            model = Model.objects.get(id=business_id)
            return {
                "id": str(model.id),
                "business_name": model.business_name,
                "contact_email": model.contact_email,
                "contact_phone": model.contact_phone,
                "service_area": model.service_area,
                "registration_identifier": getattr(model, "registration_identifier", None),
                "legal_name": getattr(model, "legal_name", None),
                "legal_form": getattr(model, "legal_form", None),
                "registered_address": getattr(model, "registered_address", None),
            }
        except Exception:
            return None


class DjangoBusinessProfileUpdater:
    """Update business profile with promoted verified data."""

    def update_fields(
        self, business_id: uuid.UUID, updates: dict[str, str | None]
    ) -> None:
        from interface.vendors.models import VendorProfile as Model

        try:
            model = Model.objects.get(id=business_id)
            for field_name, value in updates.items():
                if hasattr(model, field_name):
                    setattr(model, field_name, value)
            model.save()
        except Model.DoesNotExist:
            raise


def _model_to_domain(model) -> Promotion:
    """Convert a Django Promotion model to domain Promotion."""
    field_records = []
    if hasattr(model, "field_records"):
        for fr in model.field_records.all():
            field_records.append(FieldPromotionRecord(
                field_name=fr.field_name,
                old_value=fr.old_value,
                new_value=fr.new_value,
                source=DataSource(fr.source),
                verification_evidence_id=fr.verification_evidence_id,
            ))

    return Promotion(
        id=model.id,
        business_id=model.business_id,
        document_id=model.document_id,
        verification_case_id=model.verification_case_id,
        verification_evidence_id=model.verification_evidence_id,
        resolved_candidate_id=model.resolved_candidate_id,
        status=PromotionStatus(model.status),
        field_records=tuple(field_records),
        policy_version=model.policy_version or "",
        promoted_by=model.promoted_by,
        conflict_details=model.conflict_details,
        created_at=model.created_at,
        updated_at=model.updated_at,
    )
