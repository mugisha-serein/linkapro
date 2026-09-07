"""Tests for the Government Provider Framework.

Tests:
- Provider capability model
- Provider registry
- Provider-neutral request/result types
- Provider configuration validation
- RDB provider adapters
- Response hashing
"""

import uuid
from unittest.mock import Mock

import pytest

from infrastructure.adapters.government_provider import (
    BusinessStatusResult,
    GovernmentCapability,
    GovernmentProviderAdapter,
    GovernmentProviderRegistry,
    OfficialRegistrationVerificationRequest,
    ProviderEnvironment,
    ProviderHealthInfo,
    ProviderNeutralResult,
    RegistrationVerificationResult,
    compute_response_hash,
)
from infrastructure.adapters.rdb_provider import (
    RDBBusinessStatusProvider,
    RDBRegistrationVerificationProvider,
)


# ── Capability Model Tests ──────────────────────────────────────────


class TestGovernmentCapability:
    def test_capabilities_are_defined(self):
        """Core capabilities exist."""
        assert GovernmentCapability.REGISTRATION_VERIFICATION.value == "registration_verification"
        assert GovernmentCapability.BUSINESS_STATUS.value == "business_status"

    def test_capabilities_are_string_enum(self):
        """Capabilities can be used as strings."""
        cap = GovernmentCapability.REGISTRATION_VERIFICATION
        assert cap == "registration_verification"
        assert isinstance(cap, str)


# ── Provider Registry Tests ─────────────────────────────────────────


class TestGovernmentProviderRegistry:
    def test_register_and_resolve(self):
        """Register a provider and resolve it by capability."""
        registry = GovernmentProviderRegistry()

        mock_adapter = Mock(spec=GovernmentProviderAdapter)
        mock_adapter.provider_name = "rdb"
        mock_adapter.capabilities = {GovernmentCapability.REGISTRATION_VERIFICATION}
        mock_adapter.environment = ProviderEnvironment.PRODUCTION
        mock_adapter.is_configured = True
        mock_adapter.health.return_value = ProviderHealthInfo(configured=True)

        registry.register(mock_adapter)

        resolved = registry.resolve(
            "rdb", GovernmentCapability.REGISTRATION_VERIFICATION, ProviderEnvironment.PRODUCTION
        )
        assert resolved is mock_adapter

    def test_resolve_returns_none_for_unknown_provider(self):
        """Unknown provider returns None."""
        registry = GovernmentProviderRegistry()
        resolved = registry.resolve(
            "unknown", GovernmentCapability.REGISTRATION_VERIFICATION
        )
        assert resolved is None

    def test_resolve_returns_none_for_unsupported_capability(self):
        """Provider without the requested capability returns None."""
        registry = GovernmentProviderRegistry()

        mock_adapter = Mock(spec=GovernmentProviderAdapter)
        mock_adapter.provider_name = "rdb"
        mock_adapter.capabilities = {GovernmentCapability.REGISTRATION_VERIFICATION}
        mock_adapter.environment = ProviderEnvironment.PRODUCTION
        mock_adapter.is_configured = True
        mock_adapter.health.return_value = ProviderHealthInfo(configured=True)

        registry.register(mock_adapter)

        resolved = registry.resolve(
            "rdb", GovernmentCapability.BUSINESS_STATUS, ProviderEnvironment.PRODUCTION
        )
        assert resolved is None

    def test_resolve_returns_none_for_unconfigured_provider(self):
        """Unconfigured provider returns None."""
        registry = GovernmentProviderRegistry()

        mock_adapter = Mock(spec=GovernmentProviderAdapter)
        mock_adapter.provider_name = "rdb"
        mock_adapter.capabilities = {GovernmentCapability.REGISTRATION_VERIFICATION}
        mock_adapter.environment = ProviderEnvironment.PRODUCTION
        mock_adapter.is_configured = False
        mock_adapter.health.return_value = ProviderHealthInfo(configured=False)

        registry.register(mock_adapter)

        resolved = registry.resolve(
            "rdb", GovernmentCapability.REGISTRATION_VERIFICATION, ProviderEnvironment.PRODUCTION
        )
        assert resolved is None

    def test_list_providers(self):
        """List all registered providers."""
        registry = GovernmentProviderRegistry()

        mock_adapter = Mock(spec=GovernmentProviderAdapter)
        mock_adapter.provider_name = "rdb"
        mock_adapter.capabilities = {GovernmentCapability.REGISTRATION_VERIFICATION}
        mock_adapter.environment = ProviderEnvironment.PRODUCTION
        mock_adapter.is_configured = True
        mock_adapter.contract_version = "v1"
        mock_adapter.adapter_version = "1.0.0"
        mock_adapter.health.return_value = ProviderHealthInfo(configured=True)

        registry.register(mock_adapter)

        providers = registry.list_providers()
        assert len(providers) == 1
        assert providers[0]["provider"] == "rdb"
        assert "registration_verification" in providers[0]["capabilities"]


# ── Provider-Neutral Request/Result Tests ────────────────────────────


class TestProviderNeutralTypes:
    def test_registration_request(self):
        """Registration verification request contains minimum trusted info."""
        req = OfficialRegistrationVerificationRequest(
            registration_identifier="12345",
            legal_name="Test Company",
        )
        assert req.registration_identifier == "12345"
        assert req.legal_name == "Test Company"
        assert req.request_id  # auto-generated

    def test_status_request(self):
        """Business status request contains minimum trusted info."""
        req = BusinessStatusResult(
            outcome="verified",
            provider="rdb",
        )
        assert req.outcome == "verified"
        assert req.provider == "rdb"

    def test_registration_result(self):
        """Registration verification result has required fields."""
        result = RegistrationVerificationResult(
            outcome="verified",
            provider="rdb",
            provider_reference="REF-123",
        )
        assert result.outcome == "verified"
        assert result.provider == "rdb"
        assert result.provider_reference == "REF-123"


# ── Configuration Validation Tests ──────────────────────────────────


class TestProviderConfigurationValidator:
    def test_mock_in_production_fails(self):
        """Mock adapter in production should fail validation."""
        from infrastructure.adapters.government_provider import (
            ProviderConfigurationValidator,
        )

        class MockAdapter:
            pass

        errors = ProviderConfigurationValidator.validate_production_safety(
            "rdb", ProviderEnvironment.PRODUCTION, MockAdapter
        )
        assert len(errors) == 1
        assert "MOCK" in errors[0]

    def test_unavailable_in_production_is_valid(self):
        """Unavailable adapter in production is acceptable (fail-closed)."""
        from infrastructure.adapters.government_provider import (
            ProviderConfigurationValidator,
        )

        class UnavailableAdapter:
            pass

        errors = ProviderConfigurationValidator.validate_production_safety(
            "rdb", ProviderEnvironment.PRODUCTION, UnavailableAdapter
        )
        assert len(errors) == 0

    def test_mock_in_test_is_valid(self):
        """Mock adapter in test environment is acceptable."""
        from infrastructure.adapters.government_provider import (
            ProviderConfigurationValidator,
        )

        class MockAdapter:
            pass

        errors = ProviderConfigurationValidator.validate_production_safety(
            "rdb", ProviderEnvironment.TEST, MockAdapter
        )
        assert len(errors) == 0


# ── Response Hash Tests ─────────────────────────────────────────────


class TestResponseHashing:
    def test_response_hash_is_deterministic(self):
        """Same input produces same hash."""
        h1 = compute_response_hash("test data")
        h2 = compute_response_hash("test data")
        assert h1 == h2

    def test_response_hash_differs_for_different_input(self):
        """Different input produces different hash."""
        h1 = compute_response_hash("data A")
        h2 = compute_response_hash("data B")
        assert h1 != h2

    def test_response_hash_is_sha256(self):
        """Hash is 64 hex characters (SHA-256)."""
        h = compute_response_hash("test")
        assert len(h) == 64
        assert all(c in "0123456789abcdef" for c in h)


# ── RDB Provider Adapter Tests ──────────────────────────────────────


class TestRDBRegistrationProvider:
    def test_provider_name(self):
        """RDB registration provider has correct name."""
        mock_port = Mock()
        mock_port.is_configured = False
        provider = RDBRegistrationVerificationProvider(mock_port)
        assert provider.provider_name == "rdb"

    def test_capabilities(self):
        """RDB registration provider declares REGISTRATION_VERIFICATION."""
        mock_port = Mock()
        mock_port.is_configured = False
        provider = RDBRegistrationVerificationProvider(mock_port)
        assert GovernmentCapability.REGISTRATION_VERIFICATION in provider.capabilities

    def test_is_configured_delegates_to_port(self):
        """is_configured delegates to the underlying port."""
        mock_port = Mock()
        mock_port.is_configured = True
        provider = RDBRegistrationVerificationProvider(mock_port)
        assert provider.is_configured is True

    def test_verify_registration_delegates_to_port(self):
        """verify_registration delegates to the port and maps result."""
        from domain.documents.verification import RDBVerificationOutcome

        mock_port = Mock()
        mock_port.is_configured = True
        mock_port.verify.return_value = Mock(
            outcome=RDBVerificationOutcome.VERIFIED,
            provider="rdb",
            provider_reference="REF-123",
            matched_registration_identifier="12345",
            matched_legal_name="Test Co",
            response_hash="abc123",
            adapter_version="1.0.0",
            error_code=None,
            error_message=None,
            metadata=None,
        )

        provider = RDBRegistrationVerificationProvider(mock_port)
        result = provider.verify_registration(
            registration_identifier="12345",
            legal_name="Test Co",
        )

        assert result.outcome == "verified"
        assert result.matched_registration_identifier == "12345"
        assert result.provider == "rdb"
        mock_port.verify.assert_called_once()

    def test_health_tracks_requests(self):
        """Health info tracks request counts."""
        from domain.documents.verification import RDBVerificationOutcome

        mock_port = Mock()
        mock_port.is_configured = True
        mock_port.verify.return_value = Mock(
            outcome=RDBVerificationOutcome.VERIFIED,
            provider="rdb",
            provider_reference="REF-123",
            matched_registration_identifier="12345",
            matched_legal_name=None,
            response_hash="abc",
            adapter_version="1.0.0",
            error_code=None,
            error_message=None,
            metadata=None,
        )

        provider = RDBRegistrationVerificationProvider(mock_port)
        provider.verify_registration(registration_identifier="12345")

        health = provider.health()
        assert health.total_requests == 1
        assert health.successful_requests == 1


class TestRDBBusinessStatusProvider:
    def test_provider_name(self):
        """RDB status provider has correct name."""
        mock_port = Mock()
        mock_port.is_configured = False
        provider = RDBBusinessStatusProvider(mock_port)
        assert provider.provider_name == "rdb"

    def test_capabilities(self):
        """RDB status provider declares BUSINESS_STATUS."""
        mock_port = Mock()
        mock_port.is_configured = False
        provider = RDBBusinessStatusProvider(mock_port)
        assert GovernmentCapability.BUSINESS_STATUS in provider.capabilities

    def test_get_business_status_delegates_to_port(self):
        """get_business_status delegates to the port and maps result."""
        from domain.vendors.status import (
            AuthoritativeBusinessStatus,
            StatusVerificationOutcome,
        )

        mock_port = Mock()
        mock_port.is_configured = True
        mock_port.get_current_status.return_value = Mock(
            outcome=StatusVerificationOutcome.VERIFIED,
            authoritative_status=AuthoritativeBusinessStatus.ACTIVE,
            provider="rdb",
            provider_reference="REF-456",
            matched_registration_identifier="12345",
            matched_legal_name="Test Co",
            response_hash="def456",
            adapter_version="1.0.0",
            error_code=None,
            error_message=None,
            metadata=None,
        )

        provider = RDBBusinessStatusProvider(mock_port)
        result = provider.get_business_status(
            registration_identifier="12345",
            legal_name="Test Co",
        )

        assert result.outcome == "verified"
        assert result.authoritative_status == "active"
        assert result.provider == "rdb"
        mock_port.get_current_status.assert_called_once()
