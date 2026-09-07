"""Extensible Government Provider Framework.

Provides a reusable provider abstraction for government integrations:
- RDB registration verification
- RDB current business status
- Future: RRA, RSSB, licensing authorities, etc.

Architecture:
    Application Port
          ↓
    Provider-neutral result
          ↓
    Government Provider Adapter
          ↓
    External Government System

The Application layer never imports concrete providers.
Infrastructure implements the ports.
"""

from __future__ import annotations

import hashlib
import logging
import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Protocol

logger = logging.getLogger(__name__)


# ── Provider Capability Model ───────────────────────────────────────


class GovernmentCapability(str, Enum):
    """Explicit capabilities a government provider may support.

    Only include capabilities actually needed by the current product.
    Future capabilities may be added later.
    """

    REGISTRATION_VERIFICATION = "registration_verification"
    BUSINESS_STATUS = "business_status"
    # Future capabilities:
    # TAX_STATUS = "tax_status"
    # SOCIAL_SECURITY_STATUS = "social_security_status"
    # LICENSE_STATUS = "license_status"


class ProviderEnvironment(str, Enum):
    """Deployment environment for provider configuration."""

    SANDBOX = "sandbox"
    STAGING = "staging"
    PRODUCTION = "production"
    TEST = "test"
    DEVELOPMENT = "development"


# ── Provider-Neutral Request Objects ─────────────────────────────────


@dataclass(frozen=True)
class OfficialRegistrationVerificationRequest:
    """Provider-neutral request for registration verification.

    Contains only the minimum trusted information.
    Never includes: raw OCR, entire certificate, unnecessary PII,
    credentials, review history.
    """

    registration_identifier: str
    legal_name: str | None = None
    certificate_family: str | None = None
    request_id: str = field(default_factory=lambda: uuid.uuid4().hex)
    request_timestamp: datetime | None = None


@dataclass(frozen=True)
class BusinessStatusVerificationRequest:
    """Provider-neutral request for business status verification.

    Contains only the minimum trusted information.
    """

    registration_identifier: str
    legal_name: str | None = None
    request_id: str = field(default_factory=lambda: uuid.uuid4().hex)
    request_timestamp: datetime | None = None


# ── Provider-Neutral Result Objects ──────────────────────────────────


@dataclass(frozen=True)
class ProviderNeutralResult:
    """Base result from any government provider.

    Each provider-neutral result must contain:
    - provider
    - provider_reference
    - request_reference
    - checked_at
    - outcome
    - matched_identity
    - adapter_version
    - contract_version
    - response_hash
    """

    provider: str
    provider_reference: str = ""
    request_reference: str = ""
    checked_at: datetime | None = None
    adapter_version: str = ""
    contract_version: str = ""
    response_hash: str = ""
    error_code: str | None = None
    error_message: str | None = None
    metadata: dict | None = None


@dataclass(frozen=True)
class RegistrationVerificationResult(ProviderNeutralResult):
    """Provider-neutral result for registration verification."""

    outcome: str = "unavailable"  # verified, not_verified, unavailable, failed
    matched_registration_identifier: str | None = None
    matched_legal_name: str | None = None


@dataclass(frozen=True)
class BusinessStatusResult(ProviderNeutralResult):
    """Provider-neutral result for business status verification."""

    outcome: str = "unavailable"  # verified, not_verified, unavailable, failed
    authoritative_status: str | None = None  # active, inactive, deregistered, suspended, unknown
    matched_registration_identifier: str | None = None
    matched_legal_name: str | None = None


# ── Provider Errors ─────────────────────────────────────────────────


class ProviderError(Exception):
    """Base class for government provider errors."""


class ProviderAuthenticationError(ProviderError):
    """Authentication with the provider failed."""


class ProviderRateLimited(ProviderError):
    """Provider rate limit exceeded."""


class ProviderTimeout(ProviderError):
    """Provider request timed out."""


class ProviderUnavailable(ProviderError):
    """Provider service is unavailable."""


class ProviderContractError(ProviderError):
    """Provider response does not match expected contract/schema."""


class ProviderInvalidRequest(ProviderError):
    """Provider rejected the request as invalid."""


class ProviderIdentityMismatch(ProviderError):
    """Provider response does not match the requested identity."""


# ── Provider Health ─────────────────────────────────────────────────


@dataclass
class ProviderHealthInfo:
    """Operational health information for a provider.

    Do not expose secrets.
    Do not make provider health equal business status.
    """

    configured: bool = False
    reachable: bool = False
    authenticated: bool = False
    last_successful_call: datetime | None = None
    last_failure: datetime | None = None
    last_failure_error: str | None = None
    contract_version: str = ""
    adapter_version: str = ""
    total_requests: int = 0
    successful_requests: int = 0
    failed_requests: int = 0


# ── Provider Adapter Protocol ───────────────────────────────────────


class GovernmentProviderAdapter(ABC):
    """Abstract base for government provider adapters.

    Each adapter declares its capabilities and implements
    provider-neutral interfaces.
    """

    @property
    @abstractmethod
    def provider_name(self) -> str:
        """Unique provider identifier (e.g. 'rdb', 'rra', 'rssb')."""
        ...

    @property
    @abstractmethod
    def capabilities(self) -> set[GovernmentCapability]:
        """Set of capabilities this provider supports."""
        ...

    @property
    @abstractmethod
    def environment(self) -> ProviderEnvironment:
        """Current deployment environment."""
        ...

    @property
    @abstractmethod
    def is_configured(self) -> bool:
        """Whether this provider has valid configuration."""
        ...

    @property
    @abstractmethod
    def contract_version(self) -> str:
        """Version of the provider contract/protocol."""
        ...

    @property
    @abstractmethod
    def adapter_version(self) -> str:
        """Version of this adapter implementation."""
        ...

    @abstractmethod
    def health(self) -> ProviderHealthInfo:
        """Return current health information."""
        ...


# ── Provider Registry ───────────────────────────────────────────────


class GovernmentProviderRegistry:
    """Registry that resolves provider + capability → authorized adapter.

    Introduced at Infrastructure composition level.
    Application never imports concrete providers.
    """

    def __init__(self) -> None:
        self._providers: dict[str, GovernmentProviderAdapter] = {}
        self._health: dict[str, ProviderHealthInfo] = {}

    def register(self, adapter: GovernmentProviderAdapter) -> None:
        """Register a provider adapter."""
        key = f"{adapter.provider_name}:{adapter.environment.value}"
        self._providers[key] = adapter
        self._health[key] = adapter.health()
        logger.info(
            "Government provider registered",
            extra={
                "provider": adapter.provider_name,
                "environment": adapter.environment.value,
                "capabilities": [c.value for c in adapter.capabilities],
                "configured": adapter.is_configured,
            },
        )

    def resolve(
        self,
        provider_name: str,
        capability: GovernmentCapability,
        environment: ProviderEnvironment | None = None,
    ) -> GovernmentProviderAdapter | None:
        """Resolve a provider adapter for a given capability.

        Returns None if no matching configured provider is found.
        """
        env = environment or ProviderEnvironment.PRODUCTION
        key = f"{provider_name}:{env.value}"
        adapter = self._providers.get(key)
        if adapter is None:
            return None
        if capability not in adapter.capabilities:
            return None
        if not adapter.is_configured:
            return None
        return adapter

    def get_health(self, provider_name: str, environment: ProviderEnvironment) -> ProviderHealthInfo | None:
        """Get health information for a provider."""
        key = f"{provider_name}:{environment.value}"
        return self._health.get(key)

    def list_providers(self) -> list[dict]:
        """List all registered providers with their capabilities."""
        result = []
        for key, adapter in self._providers.items():
            result.append({
                "provider": adapter.provider_name,
                "environment": adapter.environment.value,
                "capabilities": [c.value for c in adapter.capabilities],
                "configured": adapter.is_configured,
                "contract_version": adapter.contract_version,
                "adapter_version": adapter.adapter_version,
            })
        return result


# ── Provider Configuration Validation ───────────────────────────────


class ProviderConfigurationValidator:
    """Validates provider configuration at startup.

    If required live configuration is incomplete:
        application startup
            ↓
        provider marked NOT_CONFIGURED
            ↓
        fail-closed adapter remains active
    """

    @staticmethod
    def validate_production_safety(
        provider_name: str,
        environment: ProviderEnvironment,
        adapter_class: type,
    ) -> list[str]:
        """Validate that mock/test adapters are not used in production.

        Returns list of validation errors (empty = valid).
        """
        errors = []
        class_name = adapter_class.__name__.lower()

        if environment == ProviderEnvironment.PRODUCTION:
            if "mock" in class_name:
                errors.append(
                    f"MOCK PROVIDER '{provider_name}' + PRODUCTION "
                    f"→ configuration error. Mock adapters must not be used in production."
                )
            if "unavailable" in class_name:
                # This is acceptable — fail-closed is the correct behavior
                pass

        return errors

    @staticmethod
    def validate_required_config(
        provider_name: str,
        required_vars: list[str],
    ) -> list[str]:
        """Check that required environment variables are set.

        Returns list of missing variable names.
        """
        import os
        missing = []
        for var in required_vars:
            if not os.environ.get(var):
                missing.append(var)
        return missing


# ── Response Hashing Utility ────────────────────────────────────────


def compute_response_hash(response_data: str) -> str:
    """Compute SHA-256 hash of a provider response for evidence integrity."""
    return hashlib.sha256(response_data.encode("utf-8")).hexdigest()


def compute_request_hash(request_data: str) -> str:
    """Compute SHA-256 hash of a request for idempotency tracking."""
    return hashlib.sha256(request_data.encode("utf-8")).hexdigest()
