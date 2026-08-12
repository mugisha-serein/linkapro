import ast
import importlib
import os
from pathlib import Path

FORBIDDEN_IMPORT_ROOTS = {
    "application",
    "celery",
    "cloudinary",
    "django",
    "interface",
    "infrastructure",
    "rest_framework",
    "sqlalchemy",
    "tasks",
}

PROTECTED_ASSIGNMENT_FIELDS = {
    "approval_status",
    "is_active",
    "is_deleted",
    "quality_status",
    "rejection_reason",
    "status",
    "upload_status",
    "version",
    "visibility_status",
}


def test_vendor_domain_has_no_framework_or_infrastructure_imports():
    domain_root = Path(__file__).parents[3] / "domain" / "vendors"
    offenders: list[str] = []

    for path in sorted(domain_root.rglob("*.py")):
        module = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(module):
            if isinstance(node, ast.Import):
                imported_names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                imported_names = [node.module or ""]
            else:
                continue
            for imported_name in imported_names:
                root = imported_name.split(".", 1)[0]
                if root in FORBIDDEN_IMPORT_ROOTS:
                    offenders.append(
                        f"{path.relative_to(domain_root)} imports {imported_name}"
                    )

    assert offenders == []


def test_vendor_domain_has_no_legacy_flat_modules():
    domain_root = Path(__file__).parents[3] / "domain" / "vendors"

    assert not (domain_root / "profile_completion.py").exists()
    for module_name in (
        "entities.py",
        "errors.py",
        "events.py",
        "interfaces.py",
        "validation.py",
        "package_rules.py",
        "package_edit_policy.py",
        "inquiry_policy.py",
    ):
        assert not (domain_root / module_name).exists()


def test_vendor_domain_modules_import_and_public_exports_exist():
    package = importlib.import_module("domain.vendors")

    for module_name in [
        "domain.vendors.inquiries.entity",
        "domain.vendors.inquiries.interfaces",
        "domain.vendors.inquiries.rules",
        "domain.vendors.packages.entity",
        "domain.vendors.packages.interfaces",
        "domain.vendors.packages.rules",
        "domain.vendors.portfolio.entity",
        "domain.vendors.portfolio.interfaces",
        "domain.vendors.portfolio.rules",
        "domain.vendors.profile.entity",
        "domain.vendors.profile.interfaces",
        "domain.vendors.profile.rules",
        "domain.vendors.shared.pagination",
        "domain.vendors.shared.validation",
    ]:
        importlib.import_module(module_name)

    missing_exports = [name for name in package.__all__ if not hasattr(package, name)]
    assert missing_exports == []


def test_django_setup_smoke_for_admin_autodiscovery():
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "interface.settings.test")
    os.environ["DATABASE_URL"] = "sqlite:///:memory:"
    os.environ["FASTAPI_DATABASE_URL"] = (
        "postgresql+asyncpg://user:pass@localhost/linkapro_test"
    )

    django = importlib.import_module("django")
    django.setup()


def test_vendor_domain_protected_state_is_mutated_only_by_entities():
    domain_root = Path(__file__).parents[3] / "domain" / "vendors"
    offenders: list[str] = []

    for path in sorted(domain_root.rglob("*.py")):
        if path.name == "entity.py":
            continue
        module = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(module):
            if not isinstance(node, ast.Assign):
                continue
            for target in node.targets:
                if (
                    isinstance(target, ast.Attribute)
                    and target.attr in PROTECTED_ASSIGNMENT_FIELDS
                ):
                    offenders.append(
                        f"{path.relative_to(domain_root)} assigns {target.attr}"
                    )

    assert offenders == []
