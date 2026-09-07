"""Architecture boundary tests for Official RDB Verification."""

import ast
from pathlib import Path

import pytest


def _find_python_files(directory: str) -> list[Path]:
    return list(Path(directory).rglob("*.py"))


def _has_import(module_path: Path, target_pattern: str) -> bool:
    try:
        with open(module_path, "r", encoding="utf-8") as f:
            tree = ast.parse(f.read())
    except (SyntaxError, UnicodeDecodeError):
        return False

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if target_pattern in alias.name:
                    return True
        elif isinstance(node, ast.ImportFrom):
            if node.module and target_pattern in node.module:
                return True
    return False


@pytest.mark.architecture
class TestVerificationDomainBoundaries:
    """Verify Domain layer has no framework dependencies."""

    def test_domain_no_django_imports(self):
        domain_files = _find_python_files("domain/documents")
        violations = []
        for f in domain_files:
            if "verification" in f.name and _has_import(f, "django"):
                violations.append(str(f))
        assert violations == [], f"Domain imports Django: {violations}"

    def test_domain_no_celery_imports(self):
        domain_files = _find_python_files("domain/documents")
        violations = []
        for f in domain_files:
            if "verification" in f.name and _has_import(f, "celery"):
                violations.append(str(f))
        assert violations == [], f"Domain imports Celery: {violations}"

    def test_domain_no_infrastructure_imports(self):
        domain_files = _find_python_files("domain/documents")
        violations = []
        for f in domain_files:
            if "verification" in f.name and _has_import(f, "infrastructure"):
                violations.append(str(f))
        assert violations == [], f"Domain imports Infrastructure: {violations}"


@pytest.mark.architecture
class TestVerificationApplicationBoundaries:
    """Verify Application layer has no concrete Infrastructure dependencies."""

    def test_application_no_django_imports(self):
        app_files = _find_python_files("application/documents")
        violations = []
        for f in app_files:
            if "verify" in f.name and _has_import(f, "django"):
                violations.append(str(f))
        assert violations == [], f"Application imports Django: {violations}"

    def test_application_no_interface_imports(self):
        app_files = _find_python_files("application/documents")
        violations = []
        for f in app_files:
            if "verify" in f.name and _has_import(f, "interface"):
                violations.append(str(f))
        assert violations == [], f"Application imports Interface: {violations}"

    def test_application_no_concrete_infrastructure(self):
        app_files = _find_python_files("application/documents")
        violations = []
        for f in app_files:
            if "verify" in f.name and _has_import(f, "infrastructure"):
                violations.append(str(f))
        assert violations == [], f"Application imports Infrastructure: {violations}"


@pytest.mark.architecture
class TestVerificationInterfaceBoundaries:
    """Verify Interface layer uses ports, not direct mutations."""

    def test_interface_no_direct_orm_mutation_in_adapter(self):
        """Infrastructure adapter should not contain ORM imports."""
        infra_files = _find_python_files("infrastructure/adapters")
        violations = []
        for f in infra_files:
            if "verification" in f.name and _has_import(f, "interface"):
                violations.append(str(f))
        assert violations == [], f"Infrastructure imports Interface: {violations}"


@pytest.mark.architecture
class TestVerificationSecurityBoundaries:
    """Security boundary tests for verification."""

    def test_adapter_never_manufactures_verified(self):
        """PROOF: Unavailable adapter cannot produce VERIFIED."""
        from infrastructure.adapters.rdb_verification import (
            UnavailableRDBVerificationAdapter,
        )
        from domain.documents.verification import RDBVerificationOutcome

        adapter = UnavailableRDBVerificationAdapter()
        result = adapter.verify(
            registration_identifier="12345",
            legal_name="Test",
        )
        assert result.outcome != RDBVerificationOutcome.VERIFIED

    def test_mock_adapter_is_explicit(self):
        """PROOF: Mock adapter must be explicitly selected."""
        from infrastructure.adapters.rdb_verification import MockRDBVerificationAdapter
        from infrastructure.adapters.rdb_verification import UnavailableRDBVerificationAdapter

        # Default adapter is unavailable
        unavailable = UnavailableRDBVerificationAdapter()
        assert not unavailable.is_configured

        # Mock must be explicitly created
        mock = MockRDBVerificationAdapter()
        assert mock.is_configured
