"""Candidate loader — loads extracted candidate data for validation."""

from __future__ import annotations

import uuid
from interface.documents.models import RDBExtractionCandidate as CandidateModel


class DjangoCandidateLoader:
    """Loads extracted candidate data from the database."""

    def load(self, extraction_run_id: uuid.UUID) -> dict:
        """Load candidate data for an extraction run.

        Returns a dict representation of the candidate.
        """
        candidate = CandidateModel.objects.filter(
            extraction_run_id=extraction_run_id
        ).first()

        if candidate is None:
            raise ValueError(
                f"Candidate data not found for extraction run {extraction_run_id}"
            )

        return {
            "certificate_family": candidate.certificate_family,
            "legal_name": candidate.legal_name,
            "business_name": candidate.business_name,
            "registration_identifier": candidate.registration_identifier,
            "registration_date": candidate.registration_date,
            "issue_date": candidate.issue_date,
            "printing_date": candidate.printing_date,
            "category": candidate.category,
            "legal_form": candidate.legal_form,
            "registered_address": candidate.registered_address,
            "phone": candidate.phone,
            "email": candidate.email,
            "po_box": candidate.po_box,
            "responsible_person": candidate.responsible_person,
            "parent_company": candidate.parent_company,
            "business_activities": candidate.business_activities or [],
        }
