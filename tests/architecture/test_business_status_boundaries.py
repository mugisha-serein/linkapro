"""Architecture boundary tests for Business Current Status Verification."""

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
class TestBusinessStatusDomainBoundaries:
    def test_domain_no_django_imports(self):
        domain_files = _find_python_files("domain/vendors")
        violations = []
        for f in domain_files:
            if "status" in f.name and _has_import(f, "django"):
                violations.append(str(f))
        assert violations == [], f"Domain imports Django: {violations}"

    def test_domain_no_infrastructure_imports(self):
        domain_files = _find_python_files("domain/vendors")
        violations = []
        for f in domain_files:
            if "status" in f.name and _has_import(f, "infrastructure"):
                violations.append(str(f))
        assert violations == [], f"Domain imports Infrastructure: {violations}"

    def test_domain_no_interface_imports(self):
        domain_files = _find_python_files("domain/vendors")
        violations = []
        for f in domain_files:
            if "status" in f.name and _has_import(f, "interface"):
                violations.append(str(f))
        assert violations == [], f"Domain imports Interface: {violations}"


@pytest.mark.architecture
class TestBusinessStatusApplicationBoundaries:
    def test_application_no_django_imports(self):
        app_files = _find_python_files("application/vendors")
        violations = []
        for f in app_files:
            if "status" in f.name and _has_import(f, "django"):
                violations.append(str(f))
        assert violations == [], f"Application imports Django: {violations}"

    def test_application_no_interface_imports(self):
        app_files = _find_python_files("application/vendors")
        violations = []
        for f in app_files:
            if "status" in f.name and _has_import(f, "interface"):
                violations.append(str(f))
        assert violations == [], f"Application imports Interface: {violations}"

    def test_application_no_concrete_infrastructure(self):
        app_files = _find_python_files("application/vendors")
        violations = []
        for f in app_files:
            if "status" in f.name and _has_import(f, "infrastructure"):
                violations.append(str(f))
        assert violations == [], f"Application imports Infrastructure: {violations}"


@pytest.mark.architecture
class TestBusinessStatusSecurityBoundaries:
    def test_adapter_never_manufactures_status(self):
        """PROOF: Unavailable adapter cannot produce ACTIVE/INACTIVE/DEREGISTERED."""
        from infrastructure.adapters.business_status import UnavailableBusinessStatusAdapter

        adapter = UnavailableBusinessStatusAdapter()
        result = adapter.get_current_status("test")
        assert result.authoritative_status is None

    def test_unavailable_is_not_inactive(self):
        """PROOF: Service unavailable ≠ business inactive."""
        from domain.vendors.status import AuthoritativeBusinessStatus

        assert AuthoritativeBusinessStatus.UNKNOWN != AuthoritativeBusinessStatus.INACTIVE
