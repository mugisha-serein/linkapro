import os
from pathlib import Path

import django


def _load_env_file(env_path: Path) -> None:
    if not env_path.exists():
        return

    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue

        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


_load_env_file(Path(__file__).resolve().parent / ".env")

# Force the deterministic in-memory test settings.  A local .env may set
# DJANGO_SETTINGS_MODULE to a real environment (e.g. development with a
# Postgres DATABASE_URL); setdefault would let that leak into the suite
# and tests would run against a live database.
#
# EXCEPTION: integration tests that need a real Celery broker set
# DJANGO_SETTINGS_MODULE to "interface.settings.integration" *before*
# pytest starts.  We honour that so the real broker path is exercised.
_pending = os.environ.get("DJANGO_SETTINGS_MODULE", "")
if _pending == "interface.settings.integration":
    # Integration tests — keep the real-settings module already set.
    # Ensure DJANGO_SECRET_KEY is set because interface/settings/__init__.py
    # imports base.py before integration.py can set the default.
    os.environ.setdefault(
        "DJANGO_SECRET_KEY",
        "integration-test-secret-key-do-not-use-in-production",
    )
else:
    os.environ["DJANGO_SETTINGS_MODULE"] = "interface.settings.test"
django.setup()
