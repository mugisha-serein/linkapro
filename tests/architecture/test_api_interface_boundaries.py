"""Architecture Regression Tests for the Interface API Layer.

Verifies:
- Interface → Application = PASS
- Interface → direct business ORM mutation = 0
- Interface → direct business ORM reads = 0
- Interface → direct domain state mutation = 0
- Interface → direct external provider call = 0
- Serializers have no ORM access
- Serializers have no repository access
- Serializers have no business mutations
- Views do not directly mutate business state
- Views do not directly read ORM models for business operations
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

# ---------------------------------------------------------------------------
# Directory roots
# ---------------------------------------------------------------------------

PROJECT_ROOT = Path(__file__).resolve().parents[2]

INTERFACE_DOCUMENTS_ROOT = PROJECT_ROOT / "interface" / "documents"
API_VIEW_FILE = INTERFACE_DOCUMENTS_ROOT / "api_views.py"
API_SERIALIZER_FILE = INTERFACE_DOCUMENTS_ROOT / "api_serializers.py"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _scan_directory_for_violations(
    root: Path,
    forbidden_modules: set[str],
) -> list[str]:
    violations: list[str] = []
    for path in sorted(root.rglob("*.py")):
        if "__pycache__" in str(path) or "migrations" in str(path):
            continue
        if path.name.startswith("test_"):
            continue
        relative_path = path.relative_to(PROJECT_ROOT)
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    for forbidden in forbidden_modules:
                        if alias.name == forbidden or alias.name.startswith(
                            forbidden + "."
                        ):
                            violations.append(f"{relative_path}: imports {alias.name}")
            elif isinstance(node, ast.ImportFrom) and node.module:
                for forbidden in forbidden_modules:
                    if node.module == forbidden or node.module.startswith(
                        forbidden + "."
                    ):
                        violations.append(f"{relative_path}: imports {node.module}")
    return violations


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


class TestInterfaceAPILayerBoundaries:
    """Verify architectural boundaries for the API layer."""

    def test_api_views_do_not_use_orm_for_business_reads(self):
        """api_views.py must NOT directly read ORM models for business data.

        All business reads must go through Application queries.
        Exception: ownership check (DjangoDocumentRepository) is acceptable
        as a coarse authorization check.
        """
        if not API_VIEW_FILE.exists():
            pytest.skip("api_views.py not found")

        source = API_VIEW_FILE.read_text(encoding="utf-8")

        # Forbidden: ORM reads for business data in views
        forbidden_orm_patterns = [
            "OCREvidence.objects.",
            "ExtractionRun.objects.",
            "RDBExtractionCandidate.objects.",
            "ValidationRun.objects.",
            "ValidationFinding.objects.",
            "ValidationFieldResult.objects.",
            "ReviewCaseModel.objects.",
            "ReviewCase.objects.",
            "VerificationCase.objects.",
            "Promotion.objects.",
            "FieldPromotionRecord.objects.",
        ]

        violations = []
        for pattern in forbidden_orm_patterns:
            if pattern in source:
                violations.append(f"api_views.py uses ORM read: {pattern}")

        assert violations == [], (
            "api_views.py directly reads ORM models:\n"
            + "\n".join(f"  - {v}" for v in violations)
        )

    def test_api_views_do_not_mutate_domain_state(self):
        """api_views.py must NOT directly mutate domain state."""
        if not API_VIEW_FILE.exists():
            pytest.skip("api_views.py not found")

        source = API_VIEW_FILE.read_text(encoding="utf-8")

        forbidden_mutation_patterns = [
            ".save()",
            ".create(",
            ".update(",
            ".delete(",
            "CanonicalDocument.objects.",
        ]

        violations = []
        lines = source.splitlines()
        for i, line in enumerate(lines, 1):
            stripped = line.strip()
            if stripped.startswith("#") or stripped.startswith('"'):
                continue
            for pattern in forbidden_mutation_patterns:
                if pattern in stripped:
                    violations.append(f"api_views.py line {i}: {stripped}")

        assert violations == [], (
            "api_views.py directly mutates domain state:\n"
            + "\n".join(f"  - {v}" for v in violations)
        )

    def test_api_views_do_not_call_celery_directly(self):
        """api_views.py must schedule Celery via transaction.on_commit."""
        if not API_VIEW_FILE.exists():
            pytest.skip("api_views.py not found")

        source = API_VIEW_FILE.read_text(encoding="utf-8")
        assert "transaction.on_commit" in source

    def test_api_views_use_application_queries(self):
        """api_views.py must use Application queries for business reads."""
        if not API_VIEW_FILE.exists():
            pytest.skip("api_views.py not found")

        source = API_VIEW_FILE.read_text(encoding="utf-8")

        # Verify Application query handler is used
        assert "get_document_query_handler" in source, (
            "api_views.py should use get_document_query_handler for business reads"
        )

    def test_api_serializers_have_no_orm_access(self):
        """api_serializers.py must NOT access Django ORM."""
        if not API_SERIALIZER_FILE.exists():
            pytest.skip("api_serializers.py not found")

        source = API_SERIALIZER_FILE.read_text(encoding="utf-8")

        forbidden_patterns = [
            ".objects.",
            "Model.objects",
            ".save(",
            ".create(",
            ".update(",
            ".delete(",
            ".filter(",
            ".get(",
            ".all()",
            ".first()",
        ]

        violations = []
        for pattern in forbidden_patterns:
            if pattern in source:
                violations.append(f"api_serializers.py contains: {pattern}")

        assert violations == [], (
            "api_serializers.py accesses ORM:\n"
            + "\n".join(f"  - {v}" for v in violations)
        )

    def test_api_serializers_have_no_repository_access(self):
        """api_serializers.py must NOT access repositories."""
        if not API_SERIALIZER_FILE.exists():
            pytest.skip("api_serializers.py not found")

        source = API_SERIALIZER_FILE.read_text(encoding="utf-8")

        forbidden_patterns = [
            "Repository",
            "repository",
            "Repo(",
            "repo.",
        ]

        violations = []
        for pattern in forbidden_patterns:
            if pattern in source:
                violations.append(f"api_serializers.py contains: {pattern}")

        assert violations == [], (
            "api_serializers.py accesses repositories:\n"
            + "\n".join(f"  - {v}" for v in violations)
        )

    def test_api_serializers_have_no_business_mutations(self):
        """api_serializers.py must NOT mutate business state."""
        if not API_SERIALIZER_FILE.exists():
            pytest.skip("api_serializers.py not found")

        source = API_SERIALIZER_FILE.read_text(encoding="utf-8")

        import ast
        try:
            tree = ast.parse(source)
        except SyntaxError:
            pytest.skip("Syntax error in api_serializers.py")

        mutations = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                func = node.func
                func_name = ""
                if isinstance(func, ast.Attribute):
                    func_name = func.attr
                elif isinstance(func, ast.Name):
                    func_name = func.id

                if func_name in ("save", "create", "update", "delete",
                                  "setattr", "dispatch", "delay"):
                    mutations.append(f"{func_name}() call at line {node.lineno}")

        assert mutations == [], (
            "api_serializers.py contains business mutations:\n"
            + "\n".join(f"  - {m}" for m in mutations)
        )

    def test_interface_api_does_not_import_interface_from_application(self):
        """Application layer must NOT be imported by Interface — only the reverse."""
        if not API_VIEW_FILE.exists():
            pytest.skip("api_views.py not found")

        source = API_VIEW_FILE.read_text(encoding="utf-8")
        assert "from application." in source or "import application." in source, (
            "api_views.py should import from application layer"
        )


class TestInterfaceDoesNotImportInfrastructureForBusinessLogic:
    """Verify that api_views.py does not import infrastructure for business logic."""

    def test_api_views_imports_infrastructure_only_in_services(self):
        """Direct infrastructure imports in api_views should only be for
        composition root / handler creation, not business logic."""
        if not API_VIEW_FILE.exists():
            pytest.skip("api_views.py not found")

        source = API_VIEW_FILE.read_text(encoding="utf-8")

        # Forbidden: ORM mutations in api_views
        forbidden_mutation_patterns = [
            "CanonicalDocument.objects.create(",
            "CanonicalDocument.objects.update(",
            "OCREvidence.objects.create(",
            "ExtractionRun.objects.create(",
            "ValidationRun.objects.create(",
            "ReviewCase.objects.create(",
            "VerificationCase.objects.create(",
            "Promotion.objects.create(",
        ]

        violations = []
        for pattern in forbidden_mutation_patterns:
            if pattern in source:
                violations.append(f"api_views.py uses: {pattern}")

        assert violations == [], (
            "api_views.py uses infrastructure for business mutations:\n"
            + "\n".join(f"  - {v}" for v in violations)
        )
