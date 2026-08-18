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

# Force the deterministic in-memory test settings. A local .env may set
# DJANGO_SETTINGS_MODULE to a real environment (e.g. development with a
# Postgres DATABASE_URL); setdefault would let that leak into the suite and
# tests would run against a live database. Test runs must never depend on
# the developer's local environment.
os.environ["DJANGO_SETTINGS_MODULE"] = "interface.settings.test"
django.setup()
