"""Infrastructure adapter for Official RDB Verification.

Default: UnavailableRDBVerificationAdapter — fails closed, never produces VERIFIED.
Test: MockRDBVerificationAdapter — for testing only, never selected in production.
"""

from __future__ import annotations

import hashlib
import uuid

from application.documents.verify_rdb_official import RDBVerificationResult
from domain.documents.verification import RDBVerificationOutcome


class UnavailableRDBVerificationAdapter:
    """Adapter when no authorized RDB verification mechanism is configured.

    FAILS CLOSED: always returns UNAVAILABLE, never VERIFIED.
    This is the default production adapter when no integration exists.
    """

    @property
    def is_configured(self) -> bool:
        return False

    def verify(
        self,
        registration_identifier: str | None = None,
        legal_name: str | None = None,
        certificate_family: str | None = None,
        verification_context: dict | None = None,
    ) -> RDBVerificationResult:
        """Always returns UNAVAILABLE — no real provider is configured."""
        return RDBVerificationResult(
            outcome=RDBVerificationOutcome.UNAVAILABLE,
            provider="unavailable",
            error_code="NO_VERIFICATION_MECHANISM_CONFIGURED",
            error_message=(
                "No officially documented/authorized RDB verification "
                "mechanism is configured.  Official verification remains deferred."
            ),
        )


class MockRDBVerificationAdapter:
    """Deterministic test adapter for official RDB verification.

    For testing ONLY.  Must be impossible to accidentally select in production.
    Simulates: VERIFIED, NOT_VERIFIED, UNAVAILABLE, FAILED.
    """

    def __init__(self, default_outcome: RDBVerificationOutcome = RDBVerificationOutcome.VERIFIED):
        self._default_outcome = default_outcome
        self._call_count = 0
        self._configured = True

    @property
    def is_configured(self) -> bool:
        return self._configured

    def set_outcome(self, outcome: RDBVerificationOutcome) -> None:
        """Configure the mock adapter's response outcome."""
        self._default_outcome = outcome

    def verify(
        self,
        registration_identifier: str | None = None,
        legal_name: str | None = None,
        certificate_family: str | None = None,
        verification_context: dict | None = None,
    ) -> RDBVerificationResult:
        """Simulate an RDB verification response."""
        self._call_count += 1

        if self._default_outcome == RDBVerificationOutcome.VERIFIED:
            return RDBVerificationResult(
                outcome=RDBVerificationOutcome.VERIFIED,
                provider="mock_rdb",
                provider_reference=f"MOCK-{uuid.uuid4().hex[:8]}",
                matched_registration_identifier=registration_identifier,
                matched_legal_name=legal_name,
                response_hash=hashlib.sha256(
                    f"mock_verified_{registration_identifier}".encode()
                ).hexdigest(),
                adapter_version="mock-1.0.0",
            )
        elif self._default_outcome == RDBVerificationOutcome.NOT_VERIFIED:
            return RDBVerificationResult(
                outcome=RDBVerificationOutcome.NOT_VERIFIED,
                provider="mock_rdb",
                provider_reference=f"MOCK-{uuid.uuid4().hex[:8]}",
                response_hash=hashlib.sha256(
                    f"mock_not_verified_{registration_identifier}".encode()
                ).hexdigest(),
                adapter_version="mock-1.0.0",
            )
        elif self._default_outcome == RDBVerificationOutcome.FAILED:
            return RDBVerificationResult(
                outcome=RDBVerificationOutcome.FAILED,
                provider="mock_rdb",
                error_code="MOCK_TECHNICAL_FAILURE",
                error_message="Simulated technical failure for testing.",
                adapter_version="mock-1.0.0",
            )
        else:  # UNAVAILABLE
            return RDBVerificationResult(
                outcome=RDBVerificationOutcome.UNAVAILABLE,
                provider="mock_rdb",
                error_code="MOCK_SERVICE_UNAVAILABLE",
                error_message="Simulated service unavailability for testing.",
                adapter_version="mock-1.0.0",
            )

    @property
    def call_count(self) -> int:
        return self._call_count
