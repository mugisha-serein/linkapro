"""Candidate writer — persists RDB extraction candidate data to the database."""

from __future__ import annotations

import uuid
import logging
from application.documents.classify_rdb_certificate import ClassificationResult
from application.documents.extract_rdb_fields import ExtractionResult
from interface.documents.models import (
    RDBExtractionCandidate as CandidateModel,
    RDBFieldEvidence as EvidenceModel,
)

logger = logging.getLogger(__name__)


class DjangoCandidateWriter:
    """Persists RDB extraction candidate data to the database."""

    def save_candidate(
        self,
        extraction_run_id: uuid.UUID,
        document_id: uuid.UUID,
        processing_run_id: uuid.UUID,
        classification_result: ClassificationResult,
        extraction_result: ExtractionResult | None,
    ) -> None:
        """Persist candidate data and field evidence atomically."""
        # Check idempotency
        if CandidateModel.objects.filter(
            extraction_run_id=extraction_run_id
        ).exists():
            return

        candidate = extraction_result.candidate if extraction_result else None

        # Serialize responsible person
        rp_data = None
        if candidate and candidate.responsible_person:
            rp = candidate.responsible_person
            rp_data = {
                "role": rp.role,
                "full_name": rp.full_name,
                "identity_document_type": rp.identity_document_type,
                "identity_document_number": rp.identity_document_number,
            }

        # Serialize parent company
        pc_data = None
        if candidate and candidate.parent_company:
            pc = candidate.parent_company
            pc_data = {
                "parent_company_name": pc.parent_company_name,
                "parent_company_incorporation_country": pc.parent_company_incorporation_country,
                "parent_company_address": pc.parent_company_address,
                "parent_company_registration_identifier": pc.parent_company_registration_identifier,
            }

        # Serialize activities
        activities_data = []
        if candidate:
            for act in candidate.business_activities:
                activities_data.append({
                    "code": act.code,
                    "description": act.description,
                    "activity_date": act.activity_date,
                    "is_main": act.is_main,
                })

        CandidateModel.objects.create(
            id=uuid.uuid4(),
            extraction_run_id=extraction_run_id,
            document_id=document_id,
            processing_run_id=processing_run_id,
            certificate_family=(
                classification_result.family.value
                if classification_result.family
                else None
            ),
            classification_confidence=classification_result.confidence,
            legal_name=candidate.legal_name if candidate else None,
            business_name=candidate.business_name if candidate else None,
            registration_identifier=candidate.registration_identifier if candidate else None,
            registration_date=candidate.registration_date if candidate else None,
            issue_date=candidate.issue_date if candidate else None,
            printing_date=candidate.printing_date if candidate else None,
            category=candidate.category if candidate else None,
            legal_form=candidate.legal_form if candidate else None,
            registered_address=candidate.registered_address if candidate else None,
            phone=candidate.phone if candidate else None,
            email=candidate.email if candidate else None,
            po_box=candidate.po_box if candidate else None,
            responsible_person=rp_data,
            parent_company=pc_data,
            business_activities=activities_data,
            warnings=list(candidate.warnings) if candidate else [],
        )

        # Persist field evidence
        if candidate:
            evidence_objs = []
            for fe in candidate.field_evidence:
                evidence_objs.append(
                    EvidenceModel(
                        extraction_run_id=extraction_run_id,
                        document_id=document_id,
                        field_name=fe.field_name,
                        raw_value=fe.raw_value,
                        candidate_value=fe.candidate_value,
                        confidence=fe.confidence,
                        page_number=fe.page_number,
                        bounding_box=list(fe.bounding_box) if fe.bounding_box else None,
                        source_text=fe.source_text,
                        source_region_reference=fe.source_region_reference,
                        extraction_method=fe.extraction_method,
                        extractor_version=fe.extractor_version,
                        is_ambiguous=fe.is_ambiguous,
                    )
                )
            EvidenceModel.objects.bulk_create(evidence_objs)
