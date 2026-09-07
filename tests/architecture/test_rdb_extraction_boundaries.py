"""Architecture boundary tests for RDB extraction pipeline."""

from __future__ import annotations

import ast
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DOMAIN_DOCUMENTS_ROOT = PROJECT_ROOT / "domain" / "documents"
APPLICATION_DOCUMENTS_ROOT = PROJECT_ROOT / "application" / "documents"
TASKS_ROOT = PROJECT_ROOT / "tasks"


def _scan_directory_for_violations(
    root: Path, forbidden_modules: set[str]
) -> list[str]:
    violations: list[str] = []
    for path in sorted(root.rglob("*.py")):
        if "__pycache__" in str(path) or "migrations" in str(path):
            continue
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    for forbidden in forbidden_modules:
                        if alias.name == forbidden or alias.name.startswith(forbidden + "."):
                            violations.append(f"{path.relative_to(PROJECT_ROOT)}: imports {alias.name}")
            elif isinstance(node, ast.ImportFrom) and node.module:
                for forbidden in forbidden_modules:
                    if node.module == forbidden or node.module.startswith(forbidden + "."):
                        violations.append(f"{path.relative_to(PROJECT_ROOT)}: imports {node.module}")
    return violations


def test_domain_has_no_ocr_library_imports():
    FORBIDDEN = {"pytesseract", "tesseract", "easyocr", "paddleocr", "cv2"}
    violations = _scan_directory_for_violations(DOMAIN_DOCUMENTS_ROOT, FORBIDDEN)
    assert violations == [], "Domain → OCR library violations:\n" + "\n".join(f"  - {v}" for v in violations)


def test_domain_has_no_django_imports():
    FORBIDDEN = {"django", "rest_framework"}
    violations = _scan_directory_for_violations(DOMAIN_DOCUMENTS_ROOT, FORBIDDEN)
    assert violations == [], "Domain → Django violations:\n" + "\n".join(f"  - {v}" for v in violations)


def test_application_has_no_infrastructure_imports():
    FORBIDDEN = {"infrastructure"}
    violations = _scan_directory_for_violations(APPLICATION_DOCUMENTS_ROOT, FORBIDDEN)
    assert violations == [], "Application → Infrastructure violations:\n" + "\n".join(f"  - {v}" for v in violations)


def test_application_has_no_interface_imports():
    FORBIDDEN = {"interface"}
    violations = _scan_directory_for_violations(APPLICATION_DOCUMENTS_ROOT, FORBIDDEN)
    assert violations == [], "Application → Interface violations:\n" + "\n".join(f"  - {v}" for v in violations)


def test_rdb_extraction_task_no_direct_orm_mutation():
    forbidden_patterns = [
        "ExtractionRun.objects.create(",
        "RDBExtractionCandidate.objects.create(",
        "RDBFieldEvidence.objects.create(",
        ".status =",
    ]
    path = TASKS_ROOT / "rdb_extraction_tasks.py"
    if not path.exists():
        return
    source = path.read_text(encoding="utf-8")
    violations = []
    for line_no, line in enumerate(source.splitlines(), start=1):
        stripped = line.strip()
        if stripped.startswith("#"):
            continue
        for pattern in forbidden_patterns:
            if pattern in stripped:
                violations.append(f"Line {line_no}: {stripped}")
    assert violations == [], "Task directly mutates ORM state:\n" + "\n".join(f"  - {v}" for v in violations)
