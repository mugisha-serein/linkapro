"""Application tests for the Human Review Workflow — ReviewDocumentHandler."""

import uuid
from unittest.mock import MagicMock, patch

import pytest

from application.documents.review_document import (
    ApproveReviewCaseCommand,
    AssignReviewCaseCommand,
    CloseReviewCaseCommand,
    CorrectAndApproveReviewCaseCommand,
    CreateReviewCaseCommand,
    GetReviewCaseQuery,
    GetReviewEvidenceQuery,
    ListReviewCasesQuery,
    RejectReviewCaseCommand,
    ReviewCorrectionData,
    ReviewDocumentHandler,
    StartReviewCommand,
)
from domain.documents.errors import (
    DocumentNotFoundError,
    ReviewCaseAlreadyDecided,
    ReviewCaseNotFound,
    ReviewCaseNotAssigned,
    ReviewerNotAuthorized,
)
from domain.documents.review import (
    ReviewCase,
    ReviewDecision,
    ReviewDecisionType,
    ReviewStatus,
)


# ── Mock auth service ──────────────────────────────────────────────


class MockAuthService:
    def __init__(self, authorized=True):
        self._authorized = authorized

    def is_authorized_reviewer(self, actor_id):
        return self._authorized

    def can_access_review_case(self, actor_id, case):
        return self._authorized


# ── Handler fixture ─────────────────────────────────────────────────


@pytest.fixture
def mock_document_repo():
    repo = MagicMock()
    doc = MagicMock()
    doc.id = uuid.uuid4()
    doc.owner_id = uuid.uuid4()
    doc.status = "extracted"
    repo.get_by_id.return_value = doc
    return repo


@pytest.fixture
def mock_review_repo():
    repo = MagicMock()
    repo.get_by_id.return_value = None
    repo.get_by_id_for_update.return_value = None
    repo.get_active_by_validation_run.return_value = None
    repo.save.side_effect = lambda x: x
    return repo


@pytest.fixture
def mock_evidence_loader():
    loader = MagicMock()
    loader.load.return_value = {
        "document": {"id": "test"},
        "ocr_evidence": {"engine": "tesseract"},
        "candidate": {"legal_name": "Test Corp"},
        "validation": {"overall_result": "requires_review"},
    }
    return loader


@pytest.fixture
def mock_resolved_writer():
    return MagicMock()


@pytest.fixture
def handler(mock_document_repo, mock_review_repo, mock_evidence_loader, mock_resolved_writer):
    return ReviewDocumentHandler(
        document_repo=mock_document_repo,
        review_case_repo=mock_review_repo,
        validation_run_repo=MagicMock(),
        evidence_loader=mock_evidence_loader,
        resolved_candidate_writer=mock_resolved_writer,
        auth_service=MockAuthService(),
    )


@pytest.fixture
def unauthorized_handler(mock_document_repo, mock_review_repo, mock_evidence_loader, mock_resolved_writer):
    return ReviewDocumentHandler(
        document_repo=mock_document_repo,
        review_case_repo=mock_review_repo,
        validation_run_repo=MagicMock(),
        evidence_loader=mock_evidence_loader,
        resolved_candidate_writer=mock_resolved_writer,
        auth_service=MockAuthService(authorized=False),
    )


# ── Create review case ─────────────────────────────────────────────


class TestCreateReviewCase:
    def test_creates_case(self, handler):
        cmd = CreateReviewCaseCommand(
            document_id=uuid.uuid4(),
            validation_run_id=uuid.uuid4(),
            extraction_run_id=uuid.uuid4(),
            processing_run_id=uuid.uuid4(),
            actor_id=uuid.uuid4(),
        )
        result = handler.create_review_case(cmd)
        assert result.status == "open"
        assert result.document_id is not None

    def test_unauthorized_rejected(self, unauthorized_handler):
        cmd = CreateReviewCaseCommand(
            document_id=uuid.uuid4(),
            validation_run_id=uuid.uuid4(),
            extraction_run_id=uuid.uuid4(),
            processing_run_id=uuid.uuid4(),
            actor_id=uuid.uuid4(),
        )
        with pytest.raises(ReviewerNotAuthorized):
            unauthorized_handler.create_review_case(cmd)

    def test_idempotent(self, handler, mock_review_repo):
        existing = ReviewCase(
            id=uuid.uuid4(),
            document_id=uuid.uuid4(),
            validation_run_id=uuid.uuid4(),
            extraction_run_id=uuid.uuid4(),
            processing_run_id=uuid.uuid4(),
        )
        mock_review_repo.get_active_by_validation_run.return_value = existing

        cmd = CreateReviewCaseCommand(
            document_id=existing.document_id,
            validation_run_id=existing.validation_run_id,
            extraction_run_id=existing.extraction_run_id,
            processing_run_id=existing.processing_run_id,
            actor_id=uuid.uuid4(),
        )
        result = handler.create_review_case(cmd)
        assert str(result.id) == str(existing.id)


# ── Assign reviewer ────────────────────────────────────────────────


class TestAssignReviewer:
    def test_assigns(self, handler, mock_review_repo):
        case = ReviewCase(
            id=uuid.uuid4(),
            document_id=uuid.uuid4(),
            validation_run_id=uuid.uuid4(),
            extraction_run_id=uuid.uuid4(),
            processing_run_id=uuid.uuid4(),
        )
        mock_review_repo.get_by_id_for_update.return_value = case

        cmd = AssignReviewCaseCommand(
            review_case_id=case.id,
            reviewer_id=uuid.uuid4(),
            actor_id=uuid.uuid4(),
        )
        result = handler.assign_reviewer(cmd)
        assert result.status == "assigned"

    def test_not_found(self, handler, mock_review_repo):
        mock_review_repo.get_by_id_for_update.return_value = None
        cmd = AssignReviewCaseCommand(
            review_case_id=uuid.uuid4(),
            reviewer_id=uuid.uuid4(),
            actor_id=uuid.uuid4(),
        )
        with pytest.raises(ReviewCaseNotFound):
            handler.assign_reviewer(cmd)


# ── Start review ───────────────────────────────────────────────────


class TestStartReview:
    def test_starts(self, handler, mock_review_repo):
        reviewer_id = uuid.uuid4()
        case = ReviewCase(
            id=uuid.uuid4(),
            document_id=uuid.uuid4(),
            validation_run_id=uuid.uuid4(),
            extraction_run_id=uuid.uuid4(),
            processing_run_id=uuid.uuid4(),
        )
        case.assign(reviewer_id)
        mock_review_repo.get_by_id_for_update.return_value = case

        cmd = StartReviewCommand(
            review_case_id=case.id,
            actor_id=reviewer_id,
        )
        result = handler.start_review(cmd)
        assert result.status == "in_review"


# ── Approve ────────────────────────────────────────────────────────


class TestApprove:
    def test_approves(self, handler, mock_review_repo):
        reviewer_id = uuid.uuid4()
        case = ReviewCase(
            id=uuid.uuid4(),
            document_id=uuid.uuid4(),
            validation_run_id=uuid.uuid4(),
            extraction_run_id=uuid.uuid4(),
            processing_run_id=uuid.uuid4(),
        )
        case.assign(reviewer_id)
        case.start_review(reviewer_id)
        mock_review_repo.get_by_id_for_update.return_value = case

        cmd = ApproveReviewCaseCommand(
            review_case_id=case.id,
            actor_id=reviewer_id,
            reason="Evidence is correct.",
        )
        result = handler.approve(cmd)
        assert result.status == "decided"
        assert result.decision_type == "approve"


# ── Correct and approve ────────────────────────────────────────────


class TestCorrectAndApprove:
    def test_corrects_and_approves(self, handler, mock_review_repo):
        reviewer_id = uuid.uuid4()
        case = ReviewCase(
            id=uuid.uuid4(),
            document_id=uuid.uuid4(),
            validation_run_id=uuid.uuid4(),
            extraction_run_id=uuid.uuid4(),
            processing_run_id=uuid.uuid4(),
        )
        case.assign(reviewer_id)
        case.start_review(reviewer_id)
        mock_review_repo.get_by_id_for_update.return_value = case

        cmd = CorrectAndApproveReviewCaseCommand(
            review_case_id=case.id,
            actor_id=reviewer_id,
            corrections=(
                ReviewCorrectionData(
                    field_name="legal_name",
                    corrected_value="ABC LIMITED",
                    reason="OCR truncated.",
                ),
            ),
            reason="Minor correction.",
        )
        result = handler.correct_and_approve(cmd)
        assert result.status == "decided"
        assert result.decision_type == "correct_and_approve"


# ── Reject ─────────────────────────────────────────────────────────


class TestReject:
    def test_rejects(self, handler, mock_review_repo):
        reviewer_id = uuid.uuid4()
        case = ReviewCase(
            id=uuid.uuid4(),
            document_id=uuid.uuid4(),
            validation_run_id=uuid.uuid4(),
            extraction_run_id=uuid.uuid4(),
            processing_run_id=uuid.uuid4(),
        )
        case.assign(reviewer_id)
        case.start_review(reviewer_id)
        mock_review_repo.get_by_id_for_update.return_value = case

        cmd = RejectReviewCaseCommand(
            review_case_id=case.id,
            actor_id=reviewer_id,
            reason="Document appears fraudulent.",
        )
        result = handler.reject(cmd)
        assert result.status == "decided"
        assert result.decision_type == "reject"


# ── Close ──────────────────────────────────────────────────────────


class TestClose:
    def test_closes_after_decision(self, handler, mock_review_repo):
        reviewer_id = uuid.uuid4()
        case = ReviewCase(
            id=uuid.uuid4(),
            document_id=uuid.uuid4(),
            validation_run_id=uuid.uuid4(),
            extraction_run_id=uuid.uuid4(),
            processing_run_id=uuid.uuid4(),
        )
        case.assign(reviewer_id)
        case.start_review(reviewer_id)

        decision = ReviewDecision(
            id=uuid.uuid4(),
            review_case_id=case.id,
            reviewer_id=reviewer_id,
            decision_type=ReviewDecisionType.APPROVE,
        )
        case.record_decision(decision)
        mock_review_repo.get_by_id_for_update.return_value = case

        cmd = CloseReviewCaseCommand(
            review_case_id=case.id,
            actor_id=reviewer_id,
        )
        result = handler.close(cmd)
        assert result.status == "closed"


# ── Get review case ────────────────────────────────────────────────


class TestGetReviewCase:
    def test_gets(self, handler, mock_review_repo):
        case = ReviewCase(
            id=uuid.uuid4(),
            document_id=uuid.uuid4(),
            validation_run_id=uuid.uuid4(),
            extraction_run_id=uuid.uuid4(),
            processing_run_id=uuid.uuid4(),
        )
        mock_review_repo.get_by_id.return_value = case

        query = GetReviewCaseQuery(
            review_case_id=case.id,
            actor_id=uuid.uuid4(),
        )
        result = handler.get_review_case(query)
        assert result.status == "open"

    def test_not_found(self, handler, mock_review_repo):
        mock_review_repo.get_by_id.return_value = None
        query = GetReviewCaseQuery(
            review_case_id=uuid.uuid4(),
            actor_id=uuid.uuid4(),
        )
        with pytest.raises(ReviewCaseNotFound):
            handler.get_review_case(query)


# ── Get review evidence ────────────────────────────────────────────


class TestGetReviewEvidence:
    def test_loads_evidence(self, handler, mock_review_repo):
        case = ReviewCase(
            id=uuid.uuid4(),
            document_id=uuid.uuid4(),
            validation_run_id=uuid.uuid4(),
            extraction_run_id=uuid.uuid4(),
            processing_run_id=uuid.uuid4(),
        )
        mock_review_repo.get_by_id.return_value = case

        query = GetReviewEvidenceQuery(
            review_case_id=case.id,
            actor_id=uuid.uuid4(),
        )
        result = handler.get_review_evidence(query)
        assert "document" in result.__dict__
        assert "ocr_evidence" in result.__dict__
        assert "candidate" in result.__dict__
        assert "validation" in result.__dict__


# ── List review cases ──────────────────────────────────────────────


class TestListReviewCases:
    def test_lists(self, handler, mock_review_repo):
        case = ReviewCase(
            id=uuid.uuid4(),
            document_id=uuid.uuid4(),
            validation_run_id=uuid.uuid4(),
            extraction_run_id=uuid.uuid4(),
            processing_run_id=uuid.uuid4(),
        )
        mock_review_repo.list_by_status.return_value = [case]

        query = ListReviewCasesQuery(
            status="open",
            actor_id=uuid.uuid4(),
        )
        result = handler.list_review_cases(query)
        assert len(result) == 1

    def test_invalid_status_returns_empty(self, handler):
        query = ListReviewCasesQuery(
            status="invalid_status",
            actor_id=uuid.uuid4(),
        )
        result = handler.list_review_cases(query)
        assert len(result) == 0
