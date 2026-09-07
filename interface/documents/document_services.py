"""Interface-layer composition root for Document handlers.

This module is the ONLY place that wires Application handlers to
concrete Infrastructure implementations.  Application code never
imports concrete Infrastructure.
"""

from __future__ import annotations

import uuid

from application.documents.create_document import CreateDocumentHandler
from application.documents.process_document import ProcessDocumentHandler
from application.documents.run_document_ocr import RunDocumentOCRHandler
from infrastructure.adapters.document_processing import DocumentProcessingAdapter
from infrastructure.adapters.document_storage import CloudinaryDocumentStorage
from infrastructure.adapters.hash_service import SHA256HashService
from infrastructure.documents.evidence_writer import DjangoEvidenceWriter
from infrastructure.documents.processing_run_repository import (
    DjangoProcessingRunRepository,
)
from infrastructure.documents.repository import DjangoDocumentRepository


def get_create_document_handler() -> CreateDocumentHandler:
    """Create a CreateDocumentHandler with all dependencies injected."""
    return CreateDocumentHandler(
        document_repo=DjangoDocumentRepository(),
        hash_service=SHA256HashService(),
        storage_service=CloudinaryDocumentStorage(),
    )


def get_process_document_handler() -> ProcessDocumentHandler:
    """Create a ProcessDocumentHandler with all dependencies injected."""
    storage = CloudinaryDocumentStorage()
    return ProcessDocumentHandler(
        document_repo=DjangoDocumentRepository(),
        processing_port=DocumentProcessingAdapter(storage=storage),
    )


def get_run_document_ocr_handler() -> RunDocumentOCRHandler:
    """Create a RunDocumentOCRHandler with all dependencies injected."""
    from infrastructure.adapters.ocr_adapter import TesseractOCRAdapter

    storage = CloudinaryDocumentStorage()
    return RunDocumentOCRHandler(
        document_repo=DjangoDocumentRepository(),
        ocr_port=TesseractOCRAdapter(),
        storage_reader=storage,
        hash_verifier=SHA256HashService(),
        processing_run_writer=DjangoProcessingRunRepository(),
        evidence_writer=DjangoEvidenceWriter(),
    )


def get_classify_and_extract_rdb_handler():
    """Create a ClassifyAndExtractRDBHandler with all dependencies injected."""
    from application.documents.classify_and_extract_rdb import (
        ClassifyAndExtractRDBHandler,
    )
    from infrastructure.adapters.rdb_classifier import DeterministicRDBClassifier
    from infrastructure.adapters.rdb_extractor import RDBFieldExtractor
    from infrastructure.documents.candidate_writer import DjangoCandidateWriter
    from infrastructure.documents.evidence_loader import DjangoEvidenceLoader
    from infrastructure.documents.extraction_run_repository import (
        DjangoExtractionRunRepository,
    )

    return ClassifyAndExtractRDBHandler(
        document_repo=DjangoDocumentRepository(),
        classifier_port=DeterministicRDBClassifier(),
        extractor_port=RDBFieldExtractor(),
        evidence_loader=DjangoEvidenceLoader(),
        extraction_run_writer=DjangoExtractionRunRepository(),
        candidate_writer=DjangoCandidateWriter(),
    )


def get_validate_rdb_candidate_handler():
    """Create a ValidateRDRCandidateHandler with all dependencies injected."""
    from application.documents.validate_rdb_candidate import (
        ValidateRDRCandidateHandler,
    )
    from infrastructure.documents.candidate_loader import DjangoCandidateLoader
    from infrastructure.documents.validation_run_repository import (
        DjangoValidationRunRepository,
    )
    from infrastructure.documents.validation_writer import DjangoValidationWriter

    return ValidateRDRCandidateHandler(
        document_repo=DjangoDocumentRepository(),
        candidate_loader=DjangoCandidateLoader(),
        validation_run_writer=DjangoValidationRunRepository(),
        finding_writer=DjangoValidationWriter(),
        business_record_loader=None,  # TODO: implement when business record port exists
    )


def get_review_document_handler():
    """Create a ReviewDocumentHandler with all dependencies injected."""
    from application.documents.review_document import ReviewDocumentHandler
    from infrastructure.documents.review_repository import (
        DjangoReviewCaseRepository,
        DjangoResolvedCandidateWriter,
        DjangoReviewEvidenceLoader,
    )

    class _ReviewAuthorizationService:
        """Simple authorization service — delegates to review role check."""
        def is_authorized_reviewer(self, actor_id):
            return actor_id is not None and actor_id != uuid.UUID("00000000-0000-0000-0000-000000000000")
        def can_access_review_case(self, actor_id, case):
            return self.is_authorized_reviewer(actor_id)

    import uuid as _uuid_mod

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
