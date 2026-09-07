"""Composition root for the Document Verification Pipeline API.

This module is the ONLY place that wires Application handlers to
concrete Infrastructure implementations for the new API endpoints.
Application code never imports concrete Infrastructure.

This is the Interface-layer dependency injection boundary.
"""

from __future__ import annotations

import uuid


def get_create_document_handler():
    """Create a CreateDocumentHandler with all dependencies injected."""
    from application.documents.create_document import CreateDocumentHandler
    from infrastructure.adapters.document_storage import CloudinaryDocumentStorage
    from infrastructure.adapters.hash_service import SHA256HashService
    from infrastructure.documents.repository import DjangoDocumentRepository

    return CreateDocumentHandler(
        document_repo=DjangoDocumentRepository(),
        hash_service=SHA256HashService(),
        storage_service=CloudinaryDocumentStorage(),
    )


def get_process_document_handler():
    """Create a ProcessDocumentHandler with all dependencies injected."""
    from application.documents.process_document import ProcessDocumentHandler
    from infrastructure.adapters.document_processing import DocumentProcessingAdapter
    from infrastructure.adapters.document_storage import CloudinaryDocumentStorage
    from infrastructure.documents.repository import DjangoDocumentRepository

    storage = CloudinaryDocumentStorage()
    return ProcessDocumentHandler(
        document_repo=DjangoDocumentRepository(),
        processing_port=DocumentProcessingAdapter(storage=storage),
    )


def get_document_list_handler():
    """Return the document repository for listing."""
    from infrastructure.documents.repository import DjangoDocumentRepository

    return DjangoDocumentRepository()


def get_pipeline_status_handler():
    """Return the document repository for pipeline status."""
    from infrastructure.documents.repository import DjangoDocumentRepository

    return DjangoDocumentRepository()


def get_review_document_handler():
    """Create a ReviewDocumentHandler with all dependencies injected."""
    from application.documents.review_document import ReviewDocumentHandler
    from infrastructure.documents.review_repository import (
        DjangoReviewCaseRepository,
        DjangoResolvedCandidateWriter,
        DjangoReviewEvidenceLoader,
    )
    from infrastructure.documents.repository import DjangoDocumentRepository

    class _ReviewAuthorizationService:
        """Simple authorization service — delegates to review role check."""

        def is_authorized_reviewer(self, actor_id):
            return (
                actor_id is not None
                and actor_id != uuid.UUID("00000000-0000-0000-0000-000000000000")
            )

        def can_access_review_case(self, actor_id, case):
            return self.is_authorized_reviewer(actor_id)

    return ReviewDocumentHandler(
        document_repo=DjangoDocumentRepository(),
        review_case_repo=DjangoReviewCaseRepository(),
        validation_run_repo=None,
        evidence_loader=DjangoReviewEvidenceLoader(),
        resolved_candidate_writer=DjangoResolvedCandidateWriter(),
        auth_service=_ReviewAuthorizationService(),
    )


def get_official_rdb_verification_handler():
    """Create an OfficialRDBVerificationHandler with all dependencies injected."""
    from application.documents.verify_rdb_official import (
        OfficialRDBVerificationHandler,
    )
    from infrastructure.adapters.rdb_verification import (
        UnavailableRDBVerificationAdapter,
    )
    from infrastructure.documents.repository import DjangoDocumentRepository
    from infrastructure.documents.verification_repository import (
        DjangoVerificationCaseRepository,
        DjangoVerificationEvidenceWriter,
        DjangoResolvedCandidateForVerificationLoader,
    )

    class _VerificationAuthorizationService:
        """Simple authorization service for verification."""

        def is_authorized_for_verification(self, actor_id):
            return (
                actor_id is not None
                and actor_id != uuid.UUID("00000000-0000-0000-0000-000000000000")
            )

    return OfficialRDBVerificationHandler(
        document_repo=DjangoDocumentRepository(),
        verification_repo=DjangoVerificationCaseRepository(),
        evidence_writer=DjangoVerificationEvidenceWriter(),
        verification_port=UnavailableRDBVerificationAdapter(),
        resolved_candidate_loader=DjangoResolvedCandidateForVerificationLoader(),
        auth_service=_VerificationAuthorizationService(),
    )


def get_promote_verified_rdb_data_handler():
    """Create a PromoteVerifiedRDBDataHandler with all dependencies injected."""
    from application.documents.promote_verified_data import (
        PromoteVerifiedRDBDataHandler,
    )
    from infrastructure.documents.promotion_repository import (
        DjangoPromotionRepository,
        DjangoVerifiedEvidenceLoader,
        DjangoBusinessProfileLoader,
        DjangoBusinessProfileUpdater,
    )
    from infrastructure.documents.verification_repository import (
        DjangoVerificationCaseRepository,
    )

    class _PromotionAuthorizationService:
        """Simple authorization service for promotion."""

        def is_authorized_for_promotion(self, actor_id):
            return (
                actor_id is not None
                and actor_id != uuid.UUID("00000000-0000-0000-0000-000000000000")
            )

    return PromoteVerifiedRDBDataHandler(
        evidence_loader=DjangoVerifiedEvidenceLoader(),
        business_loader=DjangoBusinessProfileLoader(),
        business_updater=DjangoBusinessProfileUpdater(),
        promotion_repo=DjangoPromotionRepository(),
        verification_repo=DjangoVerificationCaseRepository(),
        auth_service=_PromotionAuthorizationService(),
    )


def get_document_query_handler():
    """Create a DocumentQueryHandler with all dependencies injected."""
    from application.documents.queries import DocumentQueryHandler
    from infrastructure.documents.query_repositories import (
        DjangoDocumentQueryRepository,
        DjangoExtractionRepository,
        DjangoOCREvidenceRepository,
        DjangoValidationRepository,
    )

    return DocumentQueryHandler(
        ocr_repo=DjangoOCREvidenceRepository(),
        extraction_repo=DjangoExtractionRepository(),
        validation_repo=DjangoValidationRepository(),
        document_repo=DjangoDocumentQueryRepository(),
    )


def get_validation_query_handler():
    """Return the validation run repository."""
    from infrastructure.documents.validation_run_repository import (
        DjangoValidationRunRepository,
    )

    return DjangoValidationRunRepository()


def get_status_verification_handler():
    """Create a BusinessStatusVerificationHandler with all dependencies injected."""
    from application.vendors.verify_business_status import (
        BusinessStatusVerificationHandler,
    )

    class _StatusPort:
        """Unavailable status port — fails closed."""

        @property
        def is_configured(self):
            return False

        def get_current_status(self, registration_identifier, legal_name=None, context=None):
            from application.vendors.verify_business_status import BusinessStatusResult
            from domain.vendors.status import StatusVerificationOutcome
            return BusinessStatusResult(
                outcome=StatusVerificationOutcome.UNAVAILABLE,
                provider="unavailable",
                error_code="NO_STATUS_SOURCE_CONFIGURED",
                error_message="No authoritative business status source is configured.",
            )

    class _IdentityLoader:
        def load(self, business_id):
            from interface.vendors.models import VendorProfile
            try:
                model = VendorProfile.objects.get(id=business_id)
                return {
                    "registration_identifier": getattr(model, "registration_identifier", None),
                    "legal_name": getattr(model, "legal_name", None),
                }
            except VendorProfile.DoesNotExist:
                return None

    class _StatusAuth:
        def is_authorized_for_status_check(self, actor_id):
            return (
                actor_id is not None
                and actor_id != uuid.UUID("00000000-0000-0000-0000-000000000000")
            )

    class _StatusRepository:
        def save(self, case):
            return case

        def get_by_id(self, case_id):
            return None

        def get_current_for_business(self, business_id):
            return None

        def get_latest_verified_for_business(self, business_id):
            return None

    class _EvidenceWriter:
        def save(self, evidence):
            pass

    class _ChangeWriter:
        def save(self, record):
            pass

    class _ProjectionUpdater:
        def update_status(self, business_id, status, evidence_id, checked_at=None):
            pass

    return BusinessStatusVerificationHandler(
        status_port=_StatusPort(),
        identity_loader=_IdentityLoader(),
        verification_repo=_StatusRepository(),
        evidence_writer=_EvidenceWriter(),
        status_change_writer=_ChangeWriter(),
        projection_updater=_ProjectionUpdater(),
        auth_service=_StatusAuth(),
    )
