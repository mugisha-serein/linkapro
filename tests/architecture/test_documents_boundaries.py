"""Architecture boundary tests for the Documents bounded context.

Verifies:
  - domain/documents has no Django/ORM/framework imports
  - application/documents has no Interface or concrete Infrastructure imports
  - Celery document tasks do not directly mutate canonical Domain state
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
TASKS_ROOT = PROJECT_ROOT / "tasks"


# ---------------------------------------------------------------------------
# Helpers (same pattern as test_events_boundaries.py)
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


def _get_dynamic_import_modules(path: Path) -> list[str]:
    try:
        source = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return []

    modules: list[str] = []
    tree = ast.parse(source, filename=str(path))
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            func = node.func
            if isinstance(func, ast.Name) and func.id == "__import__":
                if node.args and isinstance(node.args[0], ast.Constant):
                    modules.append(node.args[0].value)
            elif isinstance(func, ast.Attribute) and func.attr == "__import__":
                if node.args and isinstance(node.args[0], ast.Constant):
                    modules.append(node.args[0].value)
    return modules


# ---------------------------------------------------------------------------
# Test: Domain Documents → no framework imports
# ---------------------------------------------------------------------------


def test_domain_documents_has_no_framework_imports():
    """domain/documents must NOT import from Django, DRF, ORM, Celery,
    Infrastructure, or Interface."""
    FORBIDDEN = {
        "django",
        "rest_framework",
        "celery",
        "infrastructure",
        "interface",
    }

    violations = _scan_directory_for_violations(
        DOMAIN_DOCUMENTS_ROOT, FORBIDDEN
    )
    # Also check dynamic __import__ calls
    for path in sorted(DOMAIN_DOCUMENTS_ROOT.rglob("*.py")):
        if "__pycache__" in str(path):
            continue
        dynamic_modules = _get_dynamic_import_modules(path)
        for module in dynamic_modules:
            for forbidden in FORBIDDEN:
                if module == forbidden or module.startswith(forbidden + "."):
                    relative_path = path.relative_to(PROJECT_ROOT)
                    violations.append(
                        f"{relative_path}: dynamic __import__ of {module}"
                    )

    assert violations == [], (
        "Domain → Framework violations found:\n"
        + "\n".join(f"  - {v}" for v in violations)
    )


# ---------------------------------------------------------------------------
# Test: Application Documents → no Interface imports
# ---------------------------------------------------------------------------


def test_application_documents_has_no_interface_imports():
    """application/documents must NOT import from Interface."""
    FORBIDDEN = {"interface"}

    violations = _scan_directory_for_violations(
        APPLICATION_DOCUMENTS_ROOT, FORBIDDEN
    )
    for path in sorted(APPLICATION_DOCUMENTS_ROOT.rglob("*.py")):
        if "__pycache__" in str(path):
            continue
        dynamic_modules = _get_dynamic_import_modules(path)
        for module in dynamic_modules:
            for forbidden in FORBIDDEN:
                if module == forbidden or module.startswith(forbidden + "."):
                    relative_path = path.relative_to(PROJECT_ROOT)
                    violations.append(
                        f"{relative_path}: dynamic __import__ of {module}"
                    )

    assert violations == [], (
        "Application → Interface violations found:\n"
        + "\n".join(f"  - {v}" for v in violations)
    )


# ---------------------------------------------------------------------------
# Test: Application Documents → no concrete Infrastructure imports
# ---------------------------------------------------------------------------


def test_application_documents_has_no_infrastructure_imports():
    """application/documents must NOT import from Infrastructure."""
    FORBIDDEN = {"infrastructure"}

    violations = _scan_directory_for_violations(
        APPLICATION_DOCUMENTS_ROOT, FORBIDDEN
    )
    for path in sorted(APPLICATION_DOCUMENTS_ROOT.rglob("*.py")):
        if "__pycache__" in str(path):
            continue
        dynamic_modules = _get_dynamic_import_modules(path)
        for module in dynamic_modules:
            for forbidden in FORBIDDEN:
                if module == forbidden or module.startswith(forbidden + "."):
                    relative_path = path.relative_to(PROJECT_ROOT)
                    violations.append(
                        f"{relative_path}: dynamic __import__ of {module}"
                    )

    assert violations == [], (
        "Application → Infrastructure violations found:\n"
        + "\n".join(f"  - {v}" for v in violations)
    )


# ---------------------------------------------------------------------------
# Test: Document tasks → no direct Domain state mutation
# ---------------------------------------------------------------------------


def test_document_tasks_do_not_directly_mutate_domain_state():
    """Celery document tasks must NOT directly mutate Document domain state.

    Lifecycle mutations must go through Application handlers → Domain methods.
    """
    document_task_files = [
        "document_tasks.py",
        "document_domain_events.py",
        "canonical_document_tasks.py",
    ]

    # Patterns that indicate direct mutation of the NEW canonical Document
    # aggregate.  We use patterns specific to the new model's fields
    # (owner_id, storage_reference, sha256, original_filename, etc.)
    # to avoid false positives on legacy VerificationDocument mutations.
    forbidden_patterns = [
        "document.owner_id =",
        "document.storage_reference =",
        "document.sha256 =",
        "document.original_filename =",
        "document.mime_type =",
        "document.file_size =",
        "document.document_type =",
        "CanonicalDocument.objects.create(",
        "CanonicalDocument.objects.update(",
    ]

    violations: list[str] = []
    for filename in document_task_files:
        path = TASKS_ROOT / filename
        if not path.exists():
            continue
        source = path.read_text(encoding="utf-8")
        relative_path = path.relative_to(PROJECT_ROOT)
        for line_no, line in enumerate(source.splitlines(), start=1):
            stripped = line.strip()
            if stripped.startswith("#"):
                continue
            for pattern in forbidden_patterns:
                if pattern in stripped:
                    violations.append(
                        f"{relative_path}:{line_no}: {stripped}"
                    )

    # NOTE: Legacy VerificationDocument mutations in document_tasks.py
    # (upload_status, verification_status, fraud_status, etc.) are
    # EXCLUDED from this gate — they operate on the legacy model and
    # will be addressed in the migration increment.

    assert violations == [], (
        "Document tasks directly mutate canonical Document state:\n"
        + "\n".join(f"  - {v}" for v in violations)
    )
