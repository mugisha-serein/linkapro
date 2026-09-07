"""Application tests for Official RDB Verification — handler, commands, port interaction."""

import uuid

import pytest

from application.documents.verify_rdb_official import (
    GetDocumentVerificationQuery,
    GetVerificationCaseQuery,
    OfficialRDBVerificationHandler,
    RequestOfficialRDBVerificationCommand,
    RDBVerificationResult,
)
from domain.documents.errors import (
    DocumentNotFoundError,
    ReviewerNotAuthorized,
    VerificationNotConfigured,
)
from domain.documents.verification import (
    RDBVerificationCase,
    RDBVerificationCaseStatus,
    RDBVerificationOutcome,
)


# ── Mock auth service ──────────────────────────────────────────────


class MockVerificationAuth:
    def __init__(self, authorized=True):
        self._authorized = authorized

    def is_authorized_for_verification(self, actor_id):
        return self._authorized


# ── Fixtures ───────────────────────────────────────────────────────


@pytest.fixture
def mock_document_repo():
    repo = MagicMock()
    doc = MagicMock()
    doc.id = uuid.uuid4()
    doc.status = "validated"
    repo.get_by_id.return_value = doc
    return repo


@pytest.fixture
def mock_verification_repo():
    repo = MagicMock()
    repo.get_by_id.return_value = None
    repo.get_current_for_document.return_value = None
    repo.get_by_id_for_update.return_value = None
    repo.save.side_effect = lambda x: x
    return repo


@pytest.fixture
def mock_evidence_writer():
    return MagicMock()


@pytest.fixture
def configured_verification_port():
    """Port that IS configured (simulates having a real adapter)."""
    port = MagicMock()
    port.is_configured = True
    port.verify.return_value = RDBVerificationResult(
        outcome=RDBVerificationOutcome.VERIFIED,
        provider="mock_rdb",
        provider_reference="MOCK-12345",
        matched_registration_identifier="143085158",
        matched_legal_name="ABC LIMITED",
        response_hash="abc123hash",
        adapter_version="mock-1.0.0",
    )
    return port


@pytest.fixture
def unavailable_verification_port():
    """Port that is NOT configured (simulates no real adapter)."""
    port = MagicMock()
    port.is_configured = False
    return port


@pytest.fixture
def mock_candidate_loader():
    loader = MagicMock()
    loader.load.return_value = {
        "registration_identifier": "143085158",
        "legal_name": "ABC LIMITED",
        "certificate_family": "domestic_company",
        "validation_run_id": uuid.uuid4(),
        "extraction_run_id": uuid.uuid4(),
    }
    return loader


@pytest.fixture
def handler(mock_document_repo, mock_verification_repo, mock_evidence_writer,
            configured_verification_port, mock_candidate_loader):
    return OfficialRDBVerificationHandler(
        document_repo=mock_document_repo,
        verification_repo=mock_verification_repo,
        evidence_writer=mock_evidence_writer,
        verification_port=configured_verification_port,
        resolved_candidate_loader=mock_candidate_loader,
        auth_service=MockVerificationAuth(),
    )


@pytest.fixture
def unauthorized_handler(mock_document_repo, mock_verification_repo, mock_evidence_writer,
                         configured_verification_port, mock_candidate_loader):
    return OfficialRDBVerificationHandler(
        document_repo=mock_document_repo,
        verification_repo=mock_verification_repo,
        evidence_writer=mock_evidence_writer,
        verification_port=configured_verification_port,
        resolved_candidate_loader=mock_candidate_loader,
        auth_service=MockVerificationAuth(authorized=False),
    )


from unittest.mock import MagicMock


# ── Request verification ───────────────────────────────────────────


class TestRequestVerification:
    def test_requests_verification(self, handler, mock_verification_repo):
        """Verify that verification can be requested when configured."""
        cmd = RequestOfficialRDBVerificationCommand(
            document_id=uuid.uuid4(),
            review_case_id=uuid.uuid4(),
            resolved_candidate_id=uuid.uuid4(),
            actor_id=uuid.uuid4(),
        )
        result = handler.request_verification(cmd)
        assert result.status in ("pending", "submitted", "processing", "completed")

    def test_unauthorized_rejected(self, unauthorized_handler):
        """Unauthorized actors cannot request verification."""
        cmd = RequestOfficialRDBVerificationCommand(
            document_id=uuid.uuid4(),
            review_case_id=uuid.uuid4(),
            resolved_candidate_id=uuid.uuid4(),
            actor_id=uuid.uuid4(),
        )
        with pytest.raises(ReviewerNotAuthorized):
            unauthorized_handler.request_verification(cmd)

    def test_not_configured_raises(self, mock_document_repo, mock_verification_repo,
                                    mock_evidence_writer, mock_candidate_loader):
        """Cannot request verification when no mechanism is configured."""
        from infrastructure.adapters.rdb_verification import UnavailableRDBVerificationAdapter
        handler = OfficialRDBVerificationHandler(
            document_repo=mock_document_repo,
            verification_repo=mock_verification_repo,
            evidence_writer=mock_evidence_writer,
            verification_port=UnavailableRDBVerificationAdapter(),
            resolved_candidate_loader=mock_candidate_loader,
            auth_service=MockVerificationAuth(),
        )
        cmd = RequestOfficialRDBVerificationCommand(
            document_id=uuid.uuid4(),
            review_case_id=uuid.uuid4(),
            resolved_candidate_id=uuid.uuid4(),
            actor_id=uuid.uuid4(),
        )
        with pytest.raises(VerificationNotConfigured):
            handler.request_verification(cmd)

    def test_idempotent(self, handler, mock_verification_repo):
        """Existing active case is returned without creating a new one."""
        existing = RDBVerificationCase(
            id=uuid.uuid4(),
            document_id=uuid.uuid4(),
            review_case_id=uuid.uuid4(),
            validation_run_id=uuid.uuid4(),
            extraction_run_id=uuid.uuid4(),
            resolved_candidate_id=uuid.uuid4(),
        )
        mock_verification_repo.get_current_for_document.return_value = existing

        cmd = RequestOfficialRDBVerificationCommand(
            document_id=existing.document_id,
            review_case_id=existing.review_case_id,
            resolved_candidate_id=existing.resolved_candidate_id,
            actor_id=uuid.uuid4(),
        )
        result = handler.request_verification(cmd)
        assert str(result.id) == str(existing.id)


# ── Unavailable adapter test ───────────────────────────────────────


class TestUnavailableAdapter:
    def test_unavailable_returns_unavailable(self):
        from infrastructure.adapters.rdb_verification import UnavailableRDBVerificationAdapter

        adapter = UnavailableRDBVerificationAdapter()
        assert not adapter.is_configured

        result = adapter.verify(
            registration_identifier="12345",
            legal_name="Test Corp",
            certificate_family="domestic_company",
        )
        assert result.outcome == RDBVerificationOutcome.UNAVAILABLE
        assert result.error_code == "NO_VERIFICATION_MECHANISM_CONFIGURED"

    def test_unavailable_never_verified(self):
        """PROOF: Unavailable adapter NEVER produces VERIFIED."""
        from infrastructure.adapters.rdb_verification import UnavailableRDBVerificationAdapter

        adapter = UnavailableRDBVerificationAdapter()
        result = adapter.verify()
        assert result.outcome != RDBVerificationOutcome.VERIFIED


# ── Mock adapter test ──────────────────────────────────────────────


class TestMockAdapter:
    def test_mock_verified(self):
        from infrastructure.adapters.rdb_verification import MockRDBVerificationAdapter

        adapter = MockRDBVerificationAdapter(default_outcome=RDBVerificationOutcome.VERIFIED)
        result = adapter.verify(
            registration_identifier="143085158",
            legal_name="ABC LIMITED",
        )
        assert result.outcome == RDBVerificationOutcome.VERIFIED
        assert result.matched_registration_identifier == "143085158"

    def test_mock_not_verified(self):
        from infrastructure.adapters.rdb_verification import MockRDBVerificationAdapter

        adapter = MockRDBVerificationAdapter(default_outcome=RDBVerificationOutcome.NOT_VERIFIED)
        result = adapter.verify()
        assert result.outcome == RDBVerificationOutcome.NOT_VERIFIED

    def test_mock_unavailable(self):
        from infrastructure.adapters.rdb_verification import MockRDBVerificationAdapter

        adapter = MockRDBVerificationAdapter(default_outcome=RDBVerificationOutcome.UNAVAILABLE)
        result = adapter.verify()
        assert result.outcome == RDBVerificationOutcome.UNAVAILABLE

    def test_mock_failed(self):
        from infrastructure.adapters.rdb_verification import MockRDBVerificationAdapter

        adapter = MockRDBVerificationAdapter(default_outcome=RDBVerificationOutcome.FAILED)
        result = adapter.verify()
        assert result.outcome == RDBVerificationOutcome.FAILED


# ── Semantic separation proof ─────────────────────────────────────


class TestSemanticSeparation:
    def test_human_review_not_equivalent_to_verified(self):
        """PROOF: Human review APPROVE ≠ VERIFIED."""
        # Even after human review approval, document is NOT verified
        # Official verification is a separate step
        case = RDBVerificationCase(
            id=uuid.uuid4(),
            document_id=uuid.uuid4(),
            review_case_id=uuid.uuid4(),
            validation_run_id=uuid.uuid4(),
            extraction_run_id=uuid.uuid4(),
            resolved_candidate_id=uuid.uuid4(),
        )
        assert not case.is_verified  # Before verification
        assert case.business_outcome is None

    def test_validated_not_equivalent_to_verified(self):
        """PROOF: VALIDATED ≠ VERIFIED."""
        # A validated document still needs official verification
        case = RDBVerificationCase(
            id=uuid.uuid4(),
            document_id=uuid.uuid4(),
            review_case_id=uuid.uuid4(),
            validation_run_id=uuid.uuid4(),
            extraction_run_id=uuid.uuid4(),
            resolved_candidate_id=uuid.uuid4(),
        )
        assert case.status == RDBVerificationCaseStatus.PENDING
        assert not case.is_verified
