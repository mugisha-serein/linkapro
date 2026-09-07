"""Architecture tests for Events context layer boundaries.

These tests use AST parsing to statically verify that forbidden
cross-layer imports do not exist.  They are the enforcement gate
for Increment 3 (Infrastructure → Interface dependency removal).
"""

from __future__ import annotations

import ast
from pathlib import Path

# ---------------------------------------------------------------------------
# Directory roots
# ---------------------------------------------------------------------------
PROJECT_ROOT = Path(__file__).resolve().parents[2]

INFRASTRUCTURE_EVENTS_ROOT = PROJECT_ROOT / "infrastructure" / "events"
TASKS_ROOT = PROJECT_ROOT / "tasks"
APPLICATION_EVENTS_ROOT = PROJECT_ROOT / "application" / "events"
INTERFACE_EVENTS_ROOT = PROJECT_ROOT / "interface" / "events"

# ---------------------------------------------------------------------------
# Forbidden imports per layer
# ---------------------------------------------------------------------------

# Infrastructure must NOT import from the Events Interface package.
INFRASTRUCTURE_EVENTS_FORBIDDEN_IMPORT_ROOTS = {
    "interface.events",
}

# Event-related Tasks must NOT import from interface.events.models.
TASKS_FORBIDDEN_IMPORT_ROOTS = {
    "interface.events",
}

# Application events must NOT import from Interface or Infrastructure.
APPLICATION_EVENTS_FORBIDDEN_IMPORT_ROOTS = {
    "interface",
    "infrastructure",
}

# No known exceptions from Increments 5/6.
# Increment 5 removed Application → Interface dependency (WorkspaceGenerationPort).
# Increment 6 removed Application → Infrastructure dependency (ActivityLogPort).
APPLICATION_EVENTS_KNOWN_EXCEPTIONS_SUBSTRINGS = ()
# Increment 7 removed the last Application → Infrastructure dependency
# (vendor read-model access in collaboration/query_handlers.py).

# Interface events views must NOT contain direct ORM business mutations.
INTERFACE_VIEWS_MUTATION_EXEMPT_FILES = set()


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _forbidden_imports_in_file(
    path: Path,
    forbidden_modules: set[str],
) -> list[str]:
    """Return a list of forbidden import module names found in a file."""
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
    """Scan all .py files in a directory tree for forbidden imports."""
    violations: list[str] = []
    for path in sorted(root.rglob("*.py")):
        if "__pycache__" in str(path) or "migrations" in str(path):
            continue
        relative_path = path.relative_to(PROJECT_ROOT)
        for module_name in _forbidden_imports_in_file(path, forbidden_modules):
            violations.append(f"{relative_path}: imports {module_name}")
    return violations


def _get_dynamic_import_modules(path: Path) -> list[str]:
    """Find dynamic __import__ calls that reference forbidden modules."""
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
# Test: Infrastructure → Interface (Events context)
# ---------------------------------------------------------------------------


def test_infrastructure_events_does_not_import_interface_events():
    """Infrastructure must NOT import from interface.events package.

    This is the core Increment 3 verification.  The infrastructure layer
    owns the persistence models (in infrastructure.events.models) and must
    not reach back into the interface layer.
    """
    violations = _scan_directory_for_violations(
        INFRASTRUCTURE_EVENTS_ROOT,
        INFRASTRUCTURE_EVENTS_FORBIDDEN_IMPORT_ROOTS,
    )
    # Also check for dynamic __import__ calls
    for path in sorted(INFRASTRUCTURE_EVENTS_ROOT.rglob("*.py")):
        if "__pycache__" in str(path):
            continue
        dynamic_modules = _get_dynamic_import_modules(path)
        for module in dynamic_modules:
            for forbidden in INFRASTRUCTURE_EVENTS_FORBIDDEN_IMPORT_ROOTS:
                if module == forbidden or module.startswith(forbidden + "."):
                    relative_path = path.relative_to(PROJECT_ROOT)
                    violations.append(
                        f"{relative_path}: dynamic __import__ of {module}"
                    )

    assert violations == [], (
        "Infrastructure → Interface violations found:\n"
        + "\n".join(f"  - {v}" for v in violations)
    )


# ---------------------------------------------------------------------------
# Test: Tasks → Interface Events
# ---------------------------------------------------------------------------


def test_event_tasks_do_not_import_interface_events_models():
    """Event-related Celery tasks must NOT import from interface.events.

    Tasks are Infrastructure orchestration and must route through
    Application/Infrastructure boundaries, not directly use Interface
    persistence models.
    """
    event_task_patterns = [
        "checklist_reminders",
        "checklist_overdue",
        "event_domain_events",
        "event_auto_complete",
        "collaboration_expiration",
    ]

    violations: list[str] = []
    for path in sorted(TASKS_ROOT.rglob("*.py")):
        if "__pycache__" in str(path):
            continue
        filename = path.stem
        if not any(pattern in filename for pattern in event_task_patterns):
            continue

        relative_path = path.relative_to(PROJECT_ROOT)
        for module_name in _forbidden_imports_in_file(
            path, TASKS_FORBIDDEN_IMPORT_ROOTS
        ):
            violations.append(f"{relative_path}: imports {module_name}")

        dynamic_modules = _get_dynamic_import_modules(path)
        for module in dynamic_modules:
            for forbidden in TASKS_FORBIDDEN_IMPORT_ROOTS:
                if module == forbidden or module.startswith(forbidden + "."):
                    violations.append(
                        f"{relative_path}: dynamic __import__ of {module}"
                    )

    assert violations == [], (
        "Task → Interface violations found:\n"
        + "\n".join(f"  - {v}" for v in violations)
    )


# ---------------------------------------------------------------------------
# Test: Application Events → Interface
# ---------------------------------------------------------------------------


def test_application_events_does_not_import_interface_or_infrastructure():
    """Application events layer must NOT import from Interface or Infrastructure.

    Application is the use-case orchestration layer and must depend only
    on Domain abstractions and Application-layer ports.
    """
    violations = _scan_directory_for_violations(
        APPLICATION_EVENTS_ROOT,
        APPLICATION_EVENTS_FORBIDDEN_IMPORT_ROOTS,
    )
    # Filter out known pre-existing exceptions (vendor read-model access)
    violations = [
        v for v in violations
        if not any(substr in v for substr in APPLICATION_EVENTS_KNOWN_EXCEPTIONS_SUBSTRINGS)
    ]
    assert violations == [], (
        "Application → Interface/Infrastructure violations found:\n"
        + "\n".join(f"  - {v}" for v in violations)
    )


# ---------------------------------------------------------------------------
# Test: Interface Events views do not contain ORM business mutations
# ---------------------------------------------------------------------------


def test_interface_events_views_no_direct_orm_business_mutations():
    """Interface Event views must NOT perform direct ORM business mutations.

    The following patterns are forbidden in interface/events/views/:
    - .objects.create()
    - .objects.update()
    - .objects.bulk_create()
    - .objects.bulk_update()

    Read-only queries (list, filter, get) are acceptable.

    NOTE: workspace.py contains pre-existing ORM mutations
    that are tracked as separate technical debt for future increments.
    It is excluded from this enforcement gate.
    """
    forbidden_patterns = [
        ".objects.create(",
        ".objects.update(",
        ".objects.bulk_create(",
        ".objects.bulk_update(",
    ]

    violations: list[str] = []
    views_root = INTERFACE_EVENTS_ROOT / "views"

    if not views_root.exists():
        return

    for path in sorted(views_root.rglob("*.py")):
        if "__pycache__" in str(path) or "migrations" in str(path):
            continue
        # Skip pre-existing violation files tracked as technical debt
        if path.name in INTERFACE_VIEWS_MUTATION_EXEMPT_FILES:
            continue
        relative_path = path.relative_to(PROJECT_ROOT)
        source = path.read_text(encoding="utf-8")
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
        "Interface ORM business mutations found:\n"
        + "\n".join(f"  - {v}" for v in violations)
    )


# ---------------------------------------------------------------------------
# Test: Domain Events is framework-independent
# ---------------------------------------------------------------------------


def test_domain_events_is_framework_independent():
    """Domain events layer must NOT import from Django, DRF, ORM, Celery."""
    DOMAIN_EVENTS_ROOT = PROJECT_ROOT / "domain" / "events"
    FRAMEWORK_FORBIDDEN = {
        "django",
        "rest_framework",
        "celery",
        "infrastructure",
        "interface",
    }

    violations = _scan_directory_for_violations(
        DOMAIN_EVENTS_ROOT,
        FRAMEWORK_FORBIDDEN,
    )
    assert violations == [], (
        "Domain → Framework violations found:\n"
        + "\n".join(f"  - {v}" for v in violations)
    )


# ---------------------------------------------------------------------------
# Test: Interface events models module defines no Django model classes
# ---------------------------------------------------------------------------


def test_interface_events_models_are_reexport_shims():
    """interface.events.models must NOT define Django model classes.

    All model definitions live in infrastructure.events.models.
    The interface.events.models package should only re-export them.
    """
    import ast

    models_root = PROJECT_ROOT / "interface" / "events" / "models"
    violations = []

    for py in sorted(models_root.glob("*.py")):
        if py.name == "__init__.py" or "__pycache__" in str(py):
            continue
        try:
            tree = ast.parse(py.read_text(encoding="utf-8"), filename=str(py))
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef):
                for base in node.bases:
                    base_name = ast.dump(base)
                    if "Model" in base_name:
                        violations.append(
                            f"{py.relative_to(PROJECT_ROOT)}: "
                            f"class {node.name} defines a Django model"
                        )

    assert violations == [], (
        "Interface events models define Django model classes:\n"
        + "\n".join(f"  - {v}" for v in violations)
        + "\n"
        + "All model definitions should live in infrastructure.events.models"
    )
