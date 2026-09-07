"""Infrastructure adapters for Business Current Status Verification.

Default: UnavailableBusinessStatusAdapter — fails closed.
Test: MockBusinessStatusAdapter — for testing only.
"""

from __future__ import annotations

import hashlib
import uuid

from application.vendors.verify_business_status import BusinessStatusResult
from domain.vendors.status import (
    AuthoritativeBusinessStatus,
    StatusVerificationOutcome,
)


class UnavailableBusinessStatusAdapter:
    """Adapter when no authorized status source is configured.

    FAILS CLOSED: always returns UNAVAILABLE, never produces a business status.
    This is the default production adapter.
    """

    @property
    def is_configured(self) -> bool:
        return False

    def get_current_status(
        self,
        registration_identifier: str,
        legal_name: str | None = None,
        context: dict | None = None,
    ) -> BusinessStatusResult:
        return BusinessStatusResult(
            outcome=StatusVerificationOutcome.UNAVAILABLE,
            provider="unavailable",
            error_code="NO_STATUS_SOURCE_CONFIGURED",
            error_message=(
                "No authorized business status source is configured. "
                "Current-status verification remains deferred."
            ),
        )


class MockBusinessStatusAdapter:
    """Deterministic test adapter for business status verification.

    For testing ONLY.  Must be impossible to select in production.
    """

    def __init__(
        self,
        default_outcome: StatusVerificationOutcome = StatusVerificationOutcome.VERIFIED,
        default_status: AuthoritativeBusinessStatus = AuthoritativeBusinessStatus.ACTIVE,
    ):
        self._default_outcome = default_outcome
        self._default_status = default_status
        self._call_count = 0
        self._configured = True

    @property
    def is_configured(self) -> bool:
        return self._configured

    def set_response(
        self,
        outcome: StatusVerificationOutcome,
        status: AuthoritativeBusinessStatus | None = None,
    ) -> None:
        self._default_outcome = outcome
        self._default_status = status

    def get_current_status(
        self,
        registration_identifier: str,
        legal_name: str | None = None,
        context: dict | None = None,
    ) -> BusinessStatusResult:
        self._call_count += 1

        if self._default_outcome == StatusVerificationOutcome.VERIFIED:
            return BusinessStatusResult(
                outcome=StatusVerificationOutcome.VERIFIED,
                authoritative_status=self._default_status,
                provider="mock_status",
                provider_reference=f"MOCK-{uuid.uuid4().hex[:8]}",
                matched_registration_identifier=registration_identifier,
                matched_legal_name=legal_name,
                response_hash=hashlib.sha256(
                    f"mock_status_{registration_identifier}_{self._default_status.value}".encode()
                ).hexdigest(),
                adapter_version="mock-1.0.0",
            )
        elif self._default_outcome == StatusVerificationOutcome.NOT_VERIFIED:
            return BusinessStatusResult(
                outcome=StatusVerificationOutcome.NOT_VERIFIED,
                provider="mock_status",
                response_hash=hashlib.sha256(
                    f"mock_not_verified_{registration_identifier}".encode()
                ).hexdigest(),
                adapter_version="mock-1.0.0",
            )
        elif self._default_outcome == StatusVerificationOutcome.FAILED:
            return BusinessStatusResult(
                outcome=StatusVerificationOutcome.FAILED,
                provider="mock_status",
                error_code="MOCK_TECHNICAL_FAILURE",
                error_message="Simulated technical failure.",
                adapter_version="mock-1.0.0",
            )
        else:  # UNAVAILABLE
            return BusinessStatusResult(
                outcome=StatusVerificationOutcome.UNAVAILABLE,
                provider="mock_status",
                error_code="MOCK_SERVICE_UNAVAILABLE",
                error_message="Simulated service unavailability.",
                adapter_version="mock-1.0.0",
            )

    @property
    def call_count(self) -> int:
        return self._call_count
