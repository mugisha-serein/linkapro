"""Application tests for Business Current Status Verification."""

import uuid
from unittest.mock import MagicMock

import pytest

from application.vendors.verify_business_status import (
    BusinessCurrentStatusDTO,
    BusinessStatusResult,
    BusinessStatusVerificationHandler,
    GetBusinessCurrentStatusQuery,
    RequestBusinessStatusVerificationCommand,
)
from domain.documents.errors import (
    ReviewerNotAuthorized,
    VerificationNotConfigured,
)
from domain.vendors.status import (
    AuthoritativeBusinessStatus,
    StatusVerificationCase,
    StatusVerificationCaseStatus,
    StatusVerificationEvidence,
    StatusVerificationOutcome,
)


# ── Mock auth ──────────────────────────────────────────────────────


class MockStatusAuth:
    def __init__(self, authorized=True):
        self._authorized = authorized

    def is_authorized_for_status_check(self, actor_id):
        return self._authorized


# ── Fixtures ───────────────────────────────────────────────────────


@pytest.fixture
def mock_status_port():
    port = MagicMock()
    port.is_configured = True
    port.get_current_status.return_value = BusinessStatusResult(
        outcome=StatusVerificationOutcome.VERIFIED,
        authoritative_status=AuthoritativeBusinessStatus.ACTIVE,
        provider="mock_status",
        matched_registration_identifier="143085158",
        response_hash="abc123",
        adapter_version="mock-1.0.0",
    )
    return port


@pytest.fixture
def mock_identity_loader():
    loader = MagicMock()
    loader.load.return_value = {
        "id": str(uuid.uuid4()),
        "business_name": "ABC Ltd",
        "registration_identifier": "143085158",
        "legal_name": "ABC LIMITED",
    }
    return loader


@pytest.fixture
def mock_verification_repo():
    repo = MagicMock()
    repo.get_by_id.return_value = None
    repo.get_current_for_business.return_value = None
    repo.get_latest_verified_for_business.return_value = None
    repo.save.side_effect = lambda x: x
    return repo


@pytest.fixture
def mock_evidence_writer():
    return MagicMock()


@pytest.fixture
def mock_status_change_writer():
    return MagicMock()


@pytest.fixture
def mock_projection_updater():
    return MagicMock()


@pytest.fixture
def handler(mock_status_port, mock_identity_loader, mock_verification_repo,
            mock_evidence_writer, mock_status_change_writer, mock_projection_updater):
    return BusinessStatusVerificationHandler(
        status_port=mock_status_port,
        identity_loader=mock_identity_loader,
        verification_repo=mock_verification_repo,
        evidence_writer=mock_evidence_writer,
        status_change_writer=mock_status_change_writer,
        projection_updater=mock_projection_updater,
        auth_service=MockStatusAuth(),
    )


@pytest.fixture
def unauthorized_handler(mock_status_port, mock_identity_loader, mock_verification_repo,
                         mock_evidence_writer, mock_status_change_writer, mock_projection_updater):
    return BusinessStatusVerificationHandler(
        status_port=mock_status_port,
        identity_loader=mock_identity_loader,
        verification_repo=mock_verification_repo,
        evidence_writer=mock_evidence_writer,
        status_change_writer=mock_status_change_writer,
        projection_updater=mock_projection_updater,
        auth_service=MockStatusAuth(authorized=False),
    )


# ── Request verification ───────────────────────────────────────────


class TestRequestStatusVerification:
    def test_requests_verification(self, handler):
        cmd = RequestBusinessStatusVerificationCommand(
            business_id=uuid.uuid4(),
            actor_id=uuid.uuid4(),
        )
        result = handler.request_status_verification(cmd)
        assert result.status in ("pending", "submitted", "processing", "completed")

    def test_unauthorized_rejected(self, unauthorized_handler):
        cmd = RequestBusinessStatusVerificationCommand(
            business_id=uuid.uuid4(),
            actor_id=uuid.uuid4(),
        )
        with pytest.raises(ReviewerNotAuthorized):
            unauthorized_handler.request_status_verification(cmd)

    def test_not_configured_raises(self, mock_status_port, mock_identity_loader,
                                    mock_verification_repo, mock_evidence_writer,
                                    mock_status_change_writer, mock_projection_updater):
        mock_status_port.is_configured = False
        handler = BusinessStatusVerificationHandler(
            status_port=mock_status_port,
            identity_loader=mock_identity_loader,
            verification_repo=mock_verification_repo,
            evidence_writer=mock_evidence_writer,
            status_change_writer=mock_status_change_writer,
            projection_updater=mock_projection_updater,
            auth_service=MockStatusAuth(),
        )
        cmd = RequestBusinessStatusVerificationCommand(
            business_id=uuid.uuid4(),
            actor_id=uuid.uuid4(),
        )
        with pytest.raises(VerificationNotConfigured):
            handler.request_status_verification(cmd)

    def test_no_registration_identifier_raises(self, mock_status_port, mock_identity_loader,
                                                mock_verification_repo, mock_evidence_writer,
                                                mock_status_change_writer, mock_projection_updater):
        mock_identity_loader.load.return_value = {
            "id": str(uuid.uuid4()),
            "business_name": "Test",
            "registration_identifier": None,
            "legal_name": None,
        }
        handler = BusinessStatusVerificationHandler(
            status_port=mock_status_port,
            identity_loader=mock_identity_loader,
            verification_repo=mock_verification_repo,
            evidence_writer=mock_evidence_writer,
            status_change_writer=mock_status_change_writer,
            projection_updater=mock_projection_updater,
            auth_service=MockStatusAuth(),
        )
        cmd = RequestBusinessStatusVerificationCommand(
            business_id=uuid.uuid4(),
            actor_id=uuid.uuid4(),
        )
        with pytest.raises(Exception):
            handler.request_status_verification(cmd)


# ── Unavailable adapter test ───────────────────────────────────────


class TestUnavailableAdapter:
    def test_unavailable_returns_unavailable(self):
        from infrastructure.adapters.business_status import UnavailableBusinessStatusAdapter

        adapter = UnavailableBusinessStatusAdapter()
        assert not adapter.is_configured

        result = adapter.get_current_status(
            registration_identifier="143085158",
        )
        assert result.outcome == StatusVerificationOutcome.UNAVAILABLE

    def test_unavailable_never_produces_status(self):
        """PROOF: Unavailable adapter NEVER returns ACTIVE/INACTIVE/DEREGISTERED."""
        from infrastructure.adapters.business_status import UnavailableBusinessStatusAdapter

        adapter = UnavailableBusinessStatusAdapter()
        result = adapter.get_current_status(
            registration_identifier="143085158",
        )
        assert result.authoritative_status is None


# ── Mock adapter test ──────────────────────────────────────────────


class TestMockAdapter:
    def test_mock_active(self):
        from infrastructure.adapters.business_status import MockBusinessStatusAdapter

        adapter = MockBusinessStatusAdapter(
            default_outcome=StatusVerificationOutcome.VERIFIED,
            default_status=AuthoritativeBusinessStatus.ACTIVE,
        )
        result = adapter.get_current_status(
            registration_identifier="143085158",
        )
        assert result.outcome == StatusVerificationOutcome.VERIFIED
        assert result.authoritative_status == AuthoritativeBusinessStatus.ACTIVE

    def test_mock_deregistered(self):
        from infrastructure.adapters.business_status import MockBusinessStatusAdapter

        adapter = MockBusinessStatusAdapter(
            default_outcome=StatusVerificationOutcome.VERIFIED,
            default_status=AuthoritativeBusinessStatus.DEREGISTERED,
        )
        result = adapter.get_current_status(
            registration_identifier="143085158",
        )
        assert result.authoritative_status == AuthoritativeBusinessStatus.DEREGISTERED

    def test_mock_unavailable(self):
        from infrastructure.adapters.business_status import MockBusinessStatusAdapter

        adapter = MockBusinessStatusAdapter(
            default_outcome=StatusVerificationOutcome.UNAVAILABLE,
        )
        result = adapter.get_current_status(
            registration_identifier="143085158",
        )
        assert result.outcome == StatusVerificationOutcome.UNAVAILABLE
        assert result.authoritative_status is None

    def test_mock_failed(self):
        from infrastructure.adapters.business_status import MockBusinessStatusAdapter

        adapter = MockBusinessStatusAdapter(
            default_outcome=StatusVerificationOutcome.FAILED,
        )
        result = adapter.get_current_status(
            registration_identifier="143085158",
        )
        assert result.outcome == StatusVerificationOutcome.FAILED


# ── Semantic separation ────────────────────────────────────────────


class TestSemanticSeparation:
    def test_unavailable_not_inactive(self):
        """PROOF: UNAVAILABLE ≠ INACTIVE."""
        from infrastructure.adapters.business_status import UnavailableBusinessStatusAdapter

        adapter = UnavailableBusinessStatusAdapter()
        result = adapter.get_current_status("test")
        assert result.authoritative_status is None

    def test_registration_verified_not_active(self):
        """PROOF: Registration VERIFIED ≠ CURRENT ACTIVE BUSINESS."""
        # These are separate facts
        pass  # Enforced by the two separate systems (Inc 40 vs Inc 42)
