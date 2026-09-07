"""RDB Government Provider Adapters.

Implements the GovernmentProviderAdapter interface for RDB:
- RDBRegistrationVerificationProvider
- RDBBusinessStatusProvider

These adapters wrap the existing application ports and provide
the provider-neutral government gateway interface.
"""

from __future__ import annotations

import hashlib
import logging
import os
import uuid
from dataclasses import dataclass
from datetime import datetime

from application.documents.verify_rdb_official import RDBVerificationResult
from application.vendors.verify_business_status import BusinessStatusResult
from domain.documents.verification import RDBVerificationOutcome
from domain.vendors.status import (
    AuthoritativeBusinessStatus,
    StatusVerificationOutcome,
)
from domain.shared.utils import utc_now

from .government_provider import (
    BusinessStatusResult as ProviderBusinessStatusResult,
    GovernmentCapability,
    GovernmentProviderAdapter,
    ProviderEnvironment,
    ProviderHealthInfo,
    ProviderNeutralResult,
    RegistrationVerificationResult,
)

logger = logging.getLogger(__name__)


# ── RDB Registration Verification Provider ──────────────────────────


class RDBRegistrationVerificationProvider(GovernmentProviderAdapter):
    """RDB registration verification provider.

    Wraps the existing RDBOfficialVerificationPort with the
    government provider framework.
    """

    ADAPTER_VERSION = "1.0.0"
    CONTRACT_VERSION = "rdb-registration-v1"

    def __init__(
        self,
        verification_port,
        environment: ProviderEnvironment = ProviderEnvironment.PRODUCTION,
    ) -> None:
        self._port = verification_port
        self._environment = environment
        self._health = ProviderHealthInfo(
            configured=verification_port.is_configured,
            adapter_version=self.ADAPTER_VERSION,
            contract_version=self.CONTRACT_VERSION,
        )

    @property
    def provider_name(self) -> str:
        return "rdb"

    @property
    def capabilities(self) -> set[GovernmentCapability]:
        return {GovernmentCapability.REGISTRATION_VERIFICATION}

    @property
    def environment(self) -> ProviderEnvironment:
        return self._environment

    @property
    def is_configured(self) -> bool:
        return self._port.is_configured

    @property
    def contract_version(self) -> str:
        return self.CONTRACT_VERSION

    @property
    def adapter_version(self) -> str:
        return self.ADAPTER_VERSION

    def health(self) -> ProviderHealthInfo:
        return self._health

    def verify_registration(
        self,
        registration_identifier: str,
        legal_name: str | None = None,
        certificate_family: str | None = None,
        verification_context: dict | None = None,
    ) -> RegistrationVerificationResult:
        """Verify registration identity against the RDB provider.

        Delegates to the existing RDBOfficialVerificationPort and
        maps the result to a provider-neutral RegistrationVerificationResult.
        """
        request_ref = verification_context.get("verification_case_id", "") if verification_context else ""

        self._health.total_requests += 1

        try:
            result: RDBVerificationResult = self._port.verify(
                registration_identifier=registration_identifier,
                legal_name=legal_name,
                certificate_family=certificate_family,
                verification_context=verification_context,
            )

            self._health.last_successful_call = utc_now()
            self._health.successful_requests += 1

            # Map RDBVerificationOutcome → provider-neutral outcome
            outcome = self._map_outcome(result.outcome)

            return RegistrationVerificationResult(
                outcome=outcome,
                provider=result.provider or "rdb",
                provider_reference=result.provider_reference,
                request_reference=request_ref,
                checked_at=utc_now(),
                matched_registration_identifier=result.matched_registration_identifier,
                matched_legal_name=result.matched_legal_name,
                adapter_version=result.adapter_version or self.ADAPTER_VERSION,
                contract_version=self.CONTRACT_VERSION,
                response_hash=result.response_hash,
                error_code=result.error_code,
                error_message=result.error_message,
                metadata=result.metadata,
            )

        except Exception as exc:
            self._health.last_failure = utc_now()
            self._health.last_failure_error = str(exc)
            self._health.failed_requests += 1
            raise

    def _map_outcome(self, outcome: RDBVerificationOutcome) -> str:
        """Map RDB verification outcome to provider-neutral outcome."""
        mapping = {
            RDBVerificationOutcome.VERIFIED: "verified",
            RDBVerificationOutcome.NOT_VERIFIED: "not_verified",
            RDBVerificationOutcome.UNAVAILABLE: "unavailable",
            RDBVerificationOutcome.FAILED: "failed",
        }
        return mapping.get(outcome, "unavailable")


# ── RDB Business Status Provider ────────────────────────────────────


class RDBBusinessStatusProvider(GovernmentProviderAdapter):
    """RDB business status provider.

    Wraps the existing AuthoritativeBusinessStatusPort with the
    government provider framework.
    """

    ADAPTER_VERSION = "1.0.0"
    CONTRACT_VERSION = "rdb-status-v1"

    def __init__(
        self,
        status_port,
        environment: ProviderEnvironment = ProviderEnvironment.PRODUCTION,
    ) -> None:
        self._port = status_port
        self._environment = environment
        self._health = ProviderHealthInfo(
            configured=status_port.is_configured,
            adapter_version=self.ADAPTER_VERSION,
            contract_version=self.CONTRACT_VERSION,
        )

    @property
    def provider_name(self) -> str:
        return "rdb"

    @property
    def capabilities(self) -> set[GovernmentCapability]:
        return {GovernmentCapability.BUSINESS_STATUS}

    @property
    def environment(self) -> ProviderEnvironment:
        return self._environment

    @property
    def is_configured(self) -> bool:
        return self._port.is_configured

    @property
    def contract_version(self) -> str:
        return self.CONTRACT_VERSION

    @property
    def adapter_version(self) -> str:
        return self.ADAPTER_VERSION

    def health(self) -> ProviderHealthInfo:
        return self._health

    def get_business_status(
        self,
        registration_identifier: str,
        legal_name: str | None = None,
        context: dict | None = None,
    ) -> ProviderBusinessStatusResult:
        """Get current business status from the RDB provider.

        Delegates to the existing AuthoritativeBusinessStatusPort and
        maps the result to a provider-neutral BusinessStatusResult.
        """
        request_ref = context.get("business_id", "") if context else ""

        self._health.total_requests += 1

        try:
            result: BusinessStatusResult = self._port.get_current_status(
                registration_identifier=registration_identifier,
                legal_name=legal_name,
                context=context,
            )

            self._health.last_successful_call = utc_now()
            self._health.successful_requests += 1

            # Map outcomes
            outcome = self._map_outcome(result.outcome)
            status = self._map_status(result.authoritative_status)

            return ProviderBusinessStatusResult(
                outcome=outcome,
                authoritative_status=status,
                provider=result.provider or "rdb",
                provider_reference=result.provider_reference,
                request_reference=request_ref,
                checked_at=utc_now(),
                matched_registration_identifier=result.matched_registration_identifier,
                matched_legal_name=result.matched_legal_name,
                adapter_version=result.adapter_version or self.ADAPTER_VERSION,
                contract_version=self.CONTRACT_VERSION,
                response_hash=result.response_hash,
                error_code=result.error_code,
                error_message=result.error_message,
                metadata=result.metadata,
            )

        except Exception as exc:
            self._health.last_failure = utc_now()
            self._health.last_failure_error = str(exc)
            self._health.failed_requests += 1
            raise

    def _map_outcome(self, outcome: StatusVerificationOutcome) -> str:
        """Map status verification outcome to provider-neutral outcome."""
        mapping = {
            StatusVerificationOutcome.VERIFIED: "verified",
            StatusVerificationOutcome.NOT_VERIFIED: "not_verified",
            StatusVerificationOutcome.UNAVAILABLE: "unavailable",
            StatusVerificationOutcome.FAILED: "failed",
        }
        return mapping.get(outcome, "unavailable")

    def _map_status(self, status: AuthoritativeBusinessStatus | None) -> str | None:
        """Map authoritative business status to provider-neutral status."""
        if status is None:
            return None
        mapping = {
            AuthoritativeBusinessStatus.ACTIVE: "active",
            AuthoritativeBusinessStatus.INACTIVE: "inactive",
            AuthoritativeBusinessStatus.DEREGISTERED: "deregistered",
            AuthoritativeBusinessStatus.SUSPENDED: "suspended",
            AuthoritativeBusinessStatus.UNKNOWN: "unknown",
        }
        return mapping.get(status, "unknown")
