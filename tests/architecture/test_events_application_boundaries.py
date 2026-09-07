"""Architecture boundary tests for Events Application layer.

Increment 5 verification: Application events code has ZERO Interface
imports.  These tests use AST parsing to statically verify the boundary.

Also verifies:
  - Infrastructure events code has zero Interface imports
  - Event-related tasks have zero Interface imports
  - Domain events remains framework-independent
"""

from __future__ import annotations

import ast
import importlib
import sys
from pathlib import Path

import pytest

# ---------------------------------------------------------------------------

PROJECT_ROOT = Path(__file__).resolve().parents[2]

APPLICATION_EVENTS_ROOT = PROJECT_ROOT / "application" / "events"
INFRASTRUCTURE_EVENTS_ROOT = PROJECT_ROOT / "infrastructure" / "events"
TASKS_ROOT = PROJECT_ROOT / "tasks"
DOMAIN_EVENTS_ROOT = PROJECT_ROOT / "domain" / "events"
INTERFACE_EVENTS_ROOT = PROJECT_ROOT / "interface" / "events"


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


class TestApplicationEventsZeroInterfaceImports:
    """Application events layer has ZERO Interface imports (Increment 5)."""

    FORBIDDEN = {"interface"}

    def test_no_static_interface_imports(self):
        violations = _scan_directory_for_violations(
            APPLICATION_EVENTS_ROOT, self.FORBIDDEN
        )
        assert violations == [], (
            "Application → Interface violations found:\n"
            + "\n".join(f"  - {v}" for v in violations)
        )

    def test_no_dynamic_interface_imports(self):
        violations: list[str] = []
        for path in sorted(APPLICATION_EVENTS_ROOT.rglob("*.py")):
            if "__pycache__" in str(path):
                continue
            dynamic_modules = _get_dynamic_import_modules(path)
            for module in dynamic_modules:
                for forbidden in self.FORBIDDEN:
                    if module == forbidden or module.startswith(forbidden + "."):
                        relative_path = path.relative_to(PROJECT_ROOT)
                        violations.append(
                            f"{relative_path}: dynamic __import__ of {module}"
                        )
        assert violations == [], (
            "Application dynamic Interface violations:\n"
            + "\n".join(f"  - {v}" for v in violations)
        )

    def test_clone_handler_has_zero_interface_imports(self):
        clone_file = APPLICATION_EVENTS_ROOT / "event" / "clone_handlers.py"
        violations = _forbidden_imports_in_file(clone_file, self.FORBIDDEN)
        assert violations == [], (
            f"clone_handlers.py has Interface imports:\n"
            + "\n".join(f"  - {v}" for v in violations)
        )

    def test_clone_handler_uses_workspace_port(self):
        """CloneEventHandler should reference WorkspaceGenerationPort, not Interface."""
        clone_file = APPLICATION_EVENTS_ROOT / "event" / "clone_handlers.py"
        source = clone_file.read_text(encoding="utf-8")
        assert "WorkspaceGenerationPort" in source
        assert "workspace_template_registry" not in source
        assert "workspace_service" not in source

    def test_all_application_event_modules_no_interface(self):
        """Every .py file in application/events/ must have zero Interface imports."""
        for path in sorted(APPLICATION_EVENTS_ROOT.rglob("*.py")):
            if "__pycache__" in str(path):
                continue
            relative_path = path.relative_to(PROJECT_ROOT)
            violations = _forbidden_imports_in_file(path, self.FORBIDDEN)
            assert violations == [], (
                f"{relative_path} has Interface imports:\n"
                + "\n".join(f"  - {v}" for v in violations)
            )


class TestInfrastructureEventsZeroInterfaceImports:
    """Infrastructure events layer has zero Interface imports."""

    FORBIDDEN = {"interface.events"}

    def test_no_interface_events_imports(self):
        violations = _scan_directory_for_violations(
            INFRASTRUCTURE_EVENTS_ROOT, self.FORBIDDEN
        )
        assert violations == [], (
            "Infrastructure → Interface violations:\n"
            + "\n".join(f"  - {v}" for v in violations)
        )


class TestEventTasksZeroInterfaceImports:
    """Event-related tasks have zero Interface imports."""

    FORBIDDEN = {"interface.events"}

    def test_no_interface_imports(self):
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
            for module_name in _forbidden_imports_in_file(path, self.FORBIDDEN):
                violations.append(f"{relative_path}: imports {module_name}")
        assert violations == [], (
            "Tasks → Interface violations:\n"
            + "\n".join(f"  - {v}" for v in violations)
        )


class TestApplicationEventsZeroInfrastructureImports:
    """Application events layer has ZERO Infrastructure imports (Increment 6).

    Known pre-existing exceptions (NOT introduced by this increment):
    - collaboration/query_handlers.py: lazy imports for vendor read-model access.
      This is tracked as separate technical debt.
    """

    FORBIDDEN = {"infrastructure"}

    # No known exceptions — Increment 7 removed the last
    # Application → Infrastructure dependency (vendor read-model access).
    KNOWN_PREEXISTING_EXCEPTIONS: set[str] = set()

    def test_no_static_infrastructure_imports(self):
        violations = _scan_directory_for_violations(
            APPLICATION_EVENTS_ROOT, self.FORBIDDEN
        )
        # Filter known pre-existing exceptions
        violations = [
            v for v in violations
            if not any(
                v.startswith(exc) or exc in v
                for exc in self.KNOWN_PREEXISTING_EXCEPTIONS
            )
        ]
        assert violations == [], (
            "Application → Infrastructure violations found:\n"
            + "\n".join(f"  - {v}" for v in violations)
        )

    def test_no_dynamic_infrastructure_imports(self):
        violations: list[str] = []
        for path in sorted(APPLICATION_EVENTS_ROOT.rglob("*.py")):
            if "__pycache__" in str(path):
                continue
            dynamic_modules = _get_dynamic_import_modules(path)
            for module in dynamic_modules:
                for forbidden in self.FORBIDDEN:
                    if module == forbidden or module.startswith(
                        forbidden + "."
                    ):
                        relative_path = path.relative_to(PROJECT_ROOT)
                        violations.append(
                            f"{relative_path}: dynamic __import__ of {module}"
                        )
        assert violations == [], (
            "Application dynamic Infrastructure violations:\n"
            + "\n".join(f"  - {v}" for v in violations)
        )

    def test_clone_handler_has_zero_infrastructure_imports(self):
        clone_file = APPLICATION_EVENTS_ROOT / "event" / "clone_handlers.py"
        violations = _forbidden_imports_in_file(clone_file, self.FORBIDDEN)
        assert violations == [], (
            f"clone_handlers.py has Infrastructure imports:\n"
            + "\n".join(f"  - {v}" for v in violations)
        )

    def test_clone_handler_uses_activity_log_port(self):
        """CloneEventHandler should reference ActivityLogPort, not infrastructure models."""
        clone_file = APPLICATION_EVENTS_ROOT / "event" / "clone_handlers.py"
        source = clone_file.read_text(encoding="utf-8")
        assert "ActivityLogPort" in source
        assert "EventActivityLog" not in source
        assert "infrastructure.events.models" not in source

    def test_all_application_event_modules_no_infrastructure(self):
        """Every .py file in application/events/ must have zero Infrastructure imports.

        Known pre-existing exceptions in collaboration/query_handlers.py are excluded.
        """
        for path in sorted(APPLICATION_EVENTS_ROOT.rglob("*.py")):
            if "__pycache__" in str(path):
                continue
            relative_path = path.relative_to(PROJECT_ROOT)
            # Skip known pre-existing exceptions
            rel_str = str(relative_path).replace("/", "\\")
            if any(exc in rel_str for exc in self.KNOWN_PREEXISTING_EXCEPTIONS):
                continue
            violations = _forbidden_imports_in_file(path, self.FORBIDDEN)
            assert violations == [], (
                f"{relative_path} has Infrastructure imports:\n"
                + "\n".join(f"  - {v}" for v in violations)
            )


class TestDomainEventsFrameworkIndependent:
    """Domain events layer must NOT import from Django, DRF, Celery, Infrastructure, Interface."""

    FORBIDDEN = {"django", "rest_framework", "celery", "infrastructure", "interface"}

    def test_no_framework_imports(self):
        violations = _scan_directory_for_violations(DOMAIN_EVENTS_ROOT, self.FORBIDDEN)
        assert violations == [], (
            "Domain → Framework violations:\n"
            + "\n".join(f"  - {v}" for v in violations)
        )
