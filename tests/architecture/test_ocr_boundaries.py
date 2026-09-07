"""Architecture boundary tests for the OCR processing pipeline.

Verifies:
  - domain/documents has no OCR library imports
  - application/documents has no OCR library or Infrastructure imports
  - Celery OCR task does not directly mutate canonical Domain state
  - Interface has no OCR library dependency
"""

from __future__ import annotations

import ast
from pathlib import Path

# ---------------------------------------------------------------------------
# Directory roots
# ---------------------------------------------------------------------------

PROJECT_ROOT = Path(__file__).resolve().parents[2]

DOMAIN_DOCUMENTS_ROOT = PROJECT_ROOT / "domain" / "documents"
APPLICATION_DOCUMENTS_ROOT = PROJECT_ROOT / "application" / "documents"
INTERFACE_DOCUMENTS_ROOT = PROJECT_ROOT / "interface" / "documents"
TASKS_ROOT = PROJECT_ROOT / "tasks"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _forbidden_imports_in_file(
    path: Path,
    forbidden_modules: set[str],
) -> list[str]:
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    except SyntaxError:
        return [f"SYNTAX ERROR: {path}"]

    violations: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                for forbidden in forbidden_modules:
                    if alias.name == forbidden or alias.name.startswith(
                        forbidden + "."
                    ):
                        violations.append(alias.name)
        elif isinstance(node, ast.ImportFrom) and node.module:
            for forbidden in forbidden_modules:
                if node.module == forbidden or node.module.startswith(
                    forbidden + "."
                ):
                    violations.append(node.module)
    return violations


def _scan_directory_for_violations(
    root: Path,
    forbidden_modules: set[str],
) -> list[str]:
    violations: list[str] = []
    for path in sorted(root.rglob("*.py")):
        if "__pycache__" in str(path) or "migrations" in str(path):
            continue
        relative_path = path.relative_to(PROJECT_ROOT)
        for module_name in _forbidden_imports_in_file(path, forbidden_modules):
            violations.append(f"{relative_path}: imports {module_name}")
    return violations


# ---------------------------------------------------------------------------
# Test: Domain Documents → no OCR library imports
# ---------------------------------------------------------------------------

def test_domain_documents_has_no_ocr_library_imports():
    """domain/documents must NOT import from OCR libraries."""
    FORBIDDEN = {"pytesseract", "tesseract", "easyocr", "paddleocr", "cv2"}
    violations = _scan_directory_for_violations(DOMAIN_DOCUMENTS_ROOT, FORBIDDEN)
    assert violations == [], (
        "Domain → OCR library violations:\n"
        + "\n".join(f"  - {v}" for v in violations)
    )


# ---------------------------------------------------------------------------
# Test: Application Documents → no OCR library or Infrastructure imports
# ---------------------------------------------------------------------------

def test_application_documents_has_no_ocr_library_imports():
    """application/documents must NOT import from OCR libraries."""
    FORBIDDEN = {"pytesseract", "tesseract", "easyocr", "paddleocr", "cv2"}
    violations = _scan_directory_for_violations(APPLICATION_DOCUMENTS_ROOT, FORBIDDEN)
    assert violations == [], (
        "Application → OCR library violations:\n"
        + "\n".join(f"  - {v}" for v in violations)
    )


def test_application_documents_has_no_infrastructure_imports():
    """application/documents must NOT import from Infrastructure."""
    FORBIDDEN = {"infrastructure"}
    violations = _scan_directory_for_violations(APPLICATION_DOCUMENTS_ROOT, FORBIDDEN)
    assert violations == [], (
        "Application → Infrastructure violations:\n"
        + "\n".join(f"  - {v}" for v in violations)
    )


# ---------------------------------------------------------------------------
# Test: Interface Documents → no OCR library imports
# ---------------------------------------------------------------------------

def test_interface_documents_has_no_ocr_library_imports():
    """interface/documents must NOT import from OCR libraries."""
    FORBIDDEN = {"pytesseract", "tesseract", "easyocr", "paddleocr", "cv2"}
    violations = _scan_directory_for_violations(INTERFACE_DOCUMENTS_ROOT, FORBIDDEN)
    assert violations == [], (
        "Interface → OCR library violations:\n"
        + "\n".join(f"  - {v}" for v in violations)
    )


# ---------------------------------------------------------------------------
# Test: Celery OCR task → no direct ORM mutations
# ---------------------------------------------------------------------------

def test_ocr_task_does_not_directly_mutate_domain_state():
    """Celery OCR task must NOT directly mutate Document/ProcessingRun state."""
    forbidden_patterns = [
        "CanonicalDocument.objects.create(",
        "CanonicalDocument.objects.update(",
        "ProcessingRun.objects.create(",
        "OCREvidence.objects.create(",
        "document.status =",
        "document.owner_id =",
        "run.status =",
    ]

    path = TASKS_ROOT / "ocr_tasks.py"
    if not path.exists():
        pytest.skip("ocr_tasks.py not found")

    source = path.read_text(encoding="utf-8")
    relative_path = path.relative_to(PROJECT_ROOT)

    violations = []
    for line_no, line in enumerate(source.splitlines(), start=1):
        stripped = line.strip()
        if stripped.startswith("#"):
            continue
        for pattern in forbidden_patterns:
            if pattern in stripped:
                violations.append(
                    f"{relative_path}:{line_no}: {stripped}"
                )

    assert violations == [], (
        "OCR task directly mutates domain state:\n"
        + "\n".join(f"  - {v}" for v in violations)
    )
