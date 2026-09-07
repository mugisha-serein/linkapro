#!/usr/bin/env bash
#
# docker-entrypoint-test.sh — Docker entrypoint for the linkapro-test service.
#
# Usage:
#   docker compose run --rm linkapro-test              # run full suite
#   docker compose run --rm linkapro-test pytest tests/identity/  # focused
#
set -euo pipefail

# ── Ensure test settings ────────────────────────────────────────
export DJANGO_SETTINGS_MODULE="${DJANGO_SETTINGS_MODULE:-interface.settings.test}"
export PYTHONPATH="/app"
export PATH="/home/django/.local/bin:$PATH"

echo "=== linkapro-test ==="
echo "DJANGO_SETTINGS_MODULE=$DJANGO_SETTINGS_MODULE"

# ── Install test dependencies ──────────────────────────────────
echo "--- Installing test dependencies ---"
pip install --quiet --no-cache-dir \
  pytest==9.1.1 \
  pytest-django==4.14.0 \
  "pytest-asyncio>=1.4.0" \
  pytest-cov==4.1.0 \
  freezegun==1.5.5 \
  factory-boy==3.3.3

# ── Migration validation ────────────────────────────────────────
# The test suite uses --nomigrations (in-memory SQLite), so formal
# migration checks are skipped.  If you need migration validation,
# run makemigrations --check separately outside the test container.

# ── Run tests ───────────────────────────────────────────────────
if [ $# -eq 0 ]; then
  echo "--- Running full test suite ---"
  exec pytest
else
  echo "--- Running: $* ---"
  exec "$@"
fi
