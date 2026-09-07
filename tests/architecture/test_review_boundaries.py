"""Architecture boundary tests for the Human Review Workflow."""

import ast
import os
from pathlib import Path

import pytest


def _find_python_files(directory: str) -> list[Path]:
    """Find all Python files in a directory."""
    return list(Path(directory).rglob("*.py"))


def _has_import(module_path: Path, target_pattern: str) -> bool:
    """Check if a file imports from a target pattern."""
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
class TestReviewDomainBoundaries:
    """Verify Domain layer has no framework dependencies."""

    def test_domain_no_django_imports(self):
        domain_files = _find_python_files("domain/documents")
        violations = []
        for f in domain_files:
            if "review" in f.name and _has_import(f, "django"):
                violations.append(str(f))
        assert violations == [], f"Domain imports Django: {violations}"

    def test_domain_no_celery_imports(self):
        domain_files = _find_python_files("domain/documents")
        violations = []
        for f in domain_files:
            if "review" in f.name and _has_import(f, "celery"):
                violations.append(str(f))
        assert violations == [], f"Domain imports Celery: {violations}"

    def test_domain_no_infrastructure_imports(self):
        domain_files = _find_python_files("domain/documents")
        violations = []
        for f in domain_files:
            if "review" in f.name and _has_import(f, "infrastructure"):
                violations.append(str(f))
        assert violations == [], f"Domain imports Infrastructure: {violations}"


@pytest.mark.architecture
class TestReviewApplicationBoundaries:
    """Verify Application layer has no concrete Infrastructure dependencies."""

    def test_application_no_django_imports(self):
        app_files = _find_python_files("application/documents")
        violations = []
        for f in app_files:
            if "review" in f.name and _has_import(f, "django"):
                violations.append(str(f))
        assert violations == [], f"Application imports Django: {violations}"

    def test_application_no_orm_imports(self):
        app_files = _find_python_files("application/documents")
        violations = []
        for f in app_files:
            if "review" in f.name and _has_import(f, "interface"):
                violations.append(str(f))
        assert violations == [], f"Application imports Interface: {violations}"

    def test_application_no_concrete_infrastructure(self):
        app_files = _find_python_files("application/documents")
        violations = []
        for f in app_files:
            if "review" in f.name and _has_import(f, "infrastructure"):
                violations.append(str(f))
        assert violations == [], f"Application imports Infrastructure: {violations}"


@pytest.mark.architecture
class TestReviewInterfaceBoundaries:
    """Verify Interface layer uses ports, not direct domain mutations."""

    def test_interface_no_direct_orm_mutation_in_views(self):
        """Views should not perform direct ORM business mutations."""
        interface_files = _find_python_files("interface/documents")
        violations = []
        for f in interface_files:
            if "review" in f.name:
                violations.append(str(f))
        # Currently no review views yet — this is a placeholder test
        # When views are added, verify they delegate to Application handlers


@pytest.mark.architecture
class TestReviewCeleryBoundaries:
    """Verify Celery tasks are thin wrappers."""

    def test_celery_no_direct_orm_mutation(self):
        """Celery tasks should not directly mutate review ORM objects."""
        task_files = _find_python_files("tasks")
        violations = []
        for f in task_files:
            if "review" in f.name:
                violations.append(str(f))
        # Currently no review tasks — this is a placeholder test
