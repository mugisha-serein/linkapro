import os
import subprocess
import sys
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[3]


def _production_env(**overrides):
    env = os.environ.copy()
    env.update(
        {
            "PYTHONPATH": str(PROJECT_ROOT),
            "DJANGO_SETTINGS_MODULE": "interface.settings.production",
            "DJANGO_SECRET_KEY": "test-secret-key",
            "DATABASE_URL": "postgres://user:pass@localhost:5432/linkapro",
            "ALLOWED_HOSTS": "api.example.test",
            "CORS_ALLOWED_ORIGINS": "https://www.linkapro.rw",
            "REDIS_URL": "redis://localhost:6379/0",
            "SENDGRID_API_KEY": "sendgrid-key",
            "DEFAULT_FROM_EMAIL": "no-reply@linkapro.rw",
            "FRONTEND_URL": "https://www.linkapro.rw",
            "PASSWORD_RESET_HASH_KEY": "password-reset-hash-key",
            "MFA_REPLAY_HMAC_KEY": "mfa-replay-hmac-key",
            "EMAIL_VERIFICATION_CODE_HASH_KEY": "email-verification-code-hash-key",
            "VAULT_ADDR": "https://vault:8200",
            "VAULT_ROLE_ID": "role-id",
            "VAULT_SECRET_ID": "secret-id",
            "VAULT_TRANSIT_KEY_NAME": "linkapro-payments-kek",
        }
    )
    for key, value in overrides.items():
        if value is None:
            env.pop(key, None)
        else:
            env[key] = value
    return env


def _import_settings(settings_module: str, env: dict[str, str]):
    return subprocess.run(
        [sys.executable, "-c", f"import {settings_module}; print('ok')"],
        cwd=PROJECT_ROOT,
        env=env,
        text=True,
        capture_output=True,
        check=False,
    )


def _run_settings_snippet(snippet: str, env: dict[str, str]):
    return subprocess.run(
        [sys.executable, "-c", snippet],
        cwd=PROJECT_ROOT,
        env=env,
        text=True,
        capture_output=True,
        check=False,
    )


def test_production_settings_raise_if_sendgrid_api_key_missing():
    result = _import_settings(
        "interface.settings.production",
        _production_env(SENDGRID_API_KEY=None),
    )

    assert result.returncode != 0
    assert "SENDGRID_API_KEY must be set for production password reset emails." in result.stderr


def test_production_settings_raise_if_default_from_email_missing():
    result = _import_settings(
        "interface.settings.production",
        _production_env(DEFAULT_FROM_EMAIL=None),
    )

    assert result.returncode != 0
    assert "DEFAULT_FROM_EMAIL must be set for production emails." in result.stderr


def test_production_settings_raise_if_frontend_url_missing():
    result = _import_settings(
        "interface.settings.production",
        _production_env(FRONTEND_URL=None),
    )

    assert result.returncode != 0
    assert "FRONTEND_URL must be set for password reset links." in result.stderr


def test_production_settings_raise_if_redis_url_missing():
    result = _import_settings(
        "interface.settings.production",
        _production_env(REDIS_URL=None),
    )

    assert result.returncode != 0
    assert "REDIS_URL must start with redis:// or rediss://" in result.stderr


def test_production_settings_raise_if_redis_url_malformed():
    result = _import_settings(
        "interface.settings.production",
        _production_env(REDIS_URL='"rediss://default:secret@example.redis:6379/0"'),
    )

    assert result.returncode != 0
    assert "REDIS_URL must start with redis:// or rediss://" in result.stderr


def test_production_settings_pass_with_required_email_env():
    result = _import_settings("interface.settings.production", _production_env())

    assert result.returncode == 0, result.stderr
    assert "ok" in result.stdout


def test_production_settings_raise_if_vault_addr_missing():
    result = _import_settings(
        "interface.settings.production",
        _production_env(VAULT_ADDR=None),
    )

    assert result.returncode != 0
    assert "VAULT_ADDR must be set for production field encryption." in result.stderr


def test_production_settings_raise_if_vault_addr_is_not_https():
    result = _import_settings(
        "interface.settings.production",
        _production_env(VAULT_ADDR="http://vault:8200"),
    )

    assert result.returncode != 0
    assert "VAULT_ADDR must be a valid HTTPS URL for production field encryption." in result.stderr


def test_production_settings_raise_if_vault_addr_is_invalid():
    result = _import_settings(
        "interface.settings.production",
        _production_env(VAULT_ADDR="not-a-url"),
    )

    assert result.returncode != 0
    assert "VAULT_ADDR must be a valid HTTPS URL for production field encryption." in result.stderr


def test_production_settings_accept_vault_credential_file_env(tmp_path):
    role_file = tmp_path / "vault_role_id"
    secret_file = tmp_path / "vault_secret_id"
    role_file.write_text(" role-id-from-file \n", encoding="utf-8")
    secret_file.write_text(" secret-id-from-file \n", encoding="utf-8")

    result = _import_settings(
        "interface.settings.production",
        _production_env(
            VAULT_ROLE_ID=None,
            VAULT_SECRET_ID=None,
            VAULT_ROLE_ID_FILE=str(role_file),
            VAULT_SECRET_ID_FILE=str(secret_file),
        ),
    )

    assert result.returncode == 0, result.stderr
    assert "ok" in result.stdout


def test_development_and_test_settings_allow_local_http_vault_addresses():
    env = os.environ.copy()
    env.update(
        {
            "PYTHONPATH": str(PROJECT_ROOT),
            "DJANGO_SETTINGS_MODULE": "interface.settings.development",
            "VAULT_ADDR": "http://127.0.0.1:8200",
        }
    )

    result = _run_settings_snippet(
        "\n".join(
            [
                "from interface.settings import development, test",
                "assert development.VAULT_ADDR == 'http://127.0.0.1:8200'",
                "assert test.VAULT_ADDR == 'http://127.0.0.1:8200'",
                "print('ok')",
            ]
        ),
        env,
    )

    assert result.returncode == 0, result.stderr
    assert "ok" in result.stdout


def test_production_settings_reject_blank_vault_credential_file(tmp_path):
    role_file = tmp_path / "vault_role_id"
    role_file.write_text(" \n", encoding="utf-8")

    result = _import_settings(
        "interface.settings.production",
        _production_env(
            VAULT_ROLE_ID=None,
            VAULT_ROLE_ID_FILE=str(role_file),
        ),
    )

    assert result.returncode != 0
    assert "VAULT_ROLE_ID_FILE must not be blank for production field encryption." in result.stderr


def test_production_settings_reject_non_positive_vault_timeouts():
    for name in ("VAULT_AUTH_TIMEOUT_SECONDS", "VAULT_REQUEST_TIMEOUT_SECONDS"):
        result = _import_settings(
            "interface.settings.production",
            _production_env(**{name: "0"}),
        )

        assert result.returncode != 0
        assert f"{name} must be a positive integer" in result.stderr


def test_production_settings_reject_non_integer_vault_timeout():
    result = _import_settings(
        "interface.settings.production",
        _production_env(VAULT_REQUEST_TIMEOUT_SECONDS="abc"),
    )

    assert result.returncode != 0
    assert "VAULT_REQUEST_TIMEOUT_SECONDS must be a positive integer" in result.stderr


def test_production_settings_reject_negative_vault_renewal_margin():
    result = _import_settings(
        "interface.settings.production",
        _production_env(VAULT_TOKEN_RENEWAL_MARGIN_SECONDS="-1"),
    )

    assert result.returncode != 0
    assert "VAULT_TOKEN_RENEWAL_MARGIN_SECONDS must be a non-negative integer" in result.stderr


def test_production_settings_raise_if_password_reset_hash_key_missing():
    result = _import_settings(
        "interface.settings.production",
        _production_env(PASSWORD_RESET_HASH_KEY=None),
    )

    assert result.returncode != 0
    assert "PASSWORD_RESET_HASH_KEY must be set" in result.stderr


def test_production_settings_raise_if_mfa_replay_hmac_key_missing():
    result = _import_settings(
        "interface.settings.production",
        _production_env(MFA_REPLAY_HMAC_KEY=None),
    )

    assert result.returncode != 0
    assert "MFA_REPLAY_HMAC_KEY must be set" in result.stderr


def test_production_settings_raise_if_email_verification_code_hash_key_missing():
    result = _import_settings(
        "interface.settings.production",
        _production_env(EMAIL_VERIFICATION_CODE_HASH_KEY=None),
    )

    assert result.returncode != 0
    assert "EMAIL_VERIFICATION_CODE_HASH_KEY must be set" in result.stderr


def test_production_settings_default_token_env_is_production():
    result = _run_settings_snippet(
        "\n".join(
            [
                "from interface.settings import production as settings",
                "assert settings.TOKEN_ENV == 'production'",
                "print('ok')",
            ]
        ),
        _production_env(TOKEN_ENV=None, PAYMENT_ENV="live"),
    )

    assert result.returncode == 0, result.stderr
    assert "ok" in result.stdout


def test_production_settings_builds_celery_databases_from_redis_url():
    result = _run_settings_snippet(
        "\n".join(
            [
                "from interface.settings import production as settings",
                "assert settings.CELERY_BROKER_URL == 'redis://localhost:6379/0'",
                "assert settings.CELERY_RESULT_BACKEND == 'redis://localhost:6379/1'",
                "assert settings.CELERY_BROKER_CONNECTION_RETRY_ON_STARTUP is True",
                "print('ok')",
            ]
        ),
        _production_env(REDIS_URL="redis://localhost:6379"),
    )

    assert result.returncode == 0, result.stderr
    assert "ok" in result.stdout


def test_production_settings_reject_empty_token_env():
    result = _import_settings(
        "interface.settings.production",
        _production_env(TOKEN_ENV=""),
    )

    assert result.returncode != 0
    assert "TOKEN_ENV must be set for production identity tokens." in result.stderr


def test_rediss_redis_url_sets_celery_ssl_options_to_cert_required():
    result = _run_settings_snippet(
        "\n".join(
            [
                "import ssl",
                "from interface.settings import production as settings",
                "assert settings.CELERY_BROKER_URL.startswith('rediss://')",
                "assert settings.CELERY_BROKER_USE_SSL['ssl_cert_reqs'] is ssl.CERT_REQUIRED",
                "assert settings.CELERY_REDIS_BACKEND_USE_SSL['ssl_cert_reqs'] is ssl.CERT_REQUIRED",
                "assert settings.CACHES['default']['OPTIONS']['ssl_cert_reqs'] is ssl.CERT_REQUIRED",
                "print('ok')",
            ]
        ),
        _production_env(REDIS_URL="rediss://default:secret@example.redis:6379/0"),
    )

    assert result.returncode == 0, result.stderr
    assert "ok" in result.stdout


def test_rediss_redis_url_builds_redis_client_with_cert_required():
    result = _run_settings_snippet(
        "\n".join(
            [
                "import ssl",
                "from unittest.mock import patch",
                "from interface.common.redis_config import get_redis_client",
                "with patch('interface.common.redis_config.Redis.from_url') as from_url:",
                "    get_redis_client()",
                "from_url.assert_called_once()",
                "assert from_url.call_args.args[0].startswith('rediss://')",
                "assert from_url.call_args.kwargs['ssl_cert_reqs'] is ssl.CERT_REQUIRED",
                "print('ok')",
            ]
        ),
        _production_env(REDIS_URL="rediss://default:secret@example.redis:6379/0"),
    )

    assert result.returncode == 0, result.stderr
    assert "ok" in result.stdout


def test_redis_url_does_not_set_celery_ssl_options():
    result = _run_settings_snippet(
        "\n".join(
            [
                "from interface.settings import production as settings",
                "assert settings.CELERY_BROKER_URL.startswith('redis://')",
                "assert not hasattr(settings, 'CELERY_BROKER_USE_SSL')",
                "assert not hasattr(settings, 'CELERY_REDIS_BACKEND_USE_SSL')",
                "assert 'OPTIONS' not in settings.CACHES['default']",
                "print('ok')",
            ]
        ),
        _production_env(REDIS_URL="redis://localhost:6379/0"),
    )

    assert result.returncode == 0, result.stderr
    assert "ok" in result.stdout


def test_celery_ssl_options_follow_final_celery_urls_not_redis_url():
    result = _run_settings_snippet(
        "\n".join(
            [
                "from interface.settings import production as settings",
                "assert settings.REDIS_URL.startswith('rediss://')",
                "assert settings.CELERY_BROKER_URL.startswith('redis://')",
                "assert settings.CELERY_RESULT_BACKEND.startswith('redis://')",
                "assert not hasattr(settings, 'CELERY_BROKER_USE_SSL')",
                "assert not hasattr(settings, 'CELERY_REDIS_BACKEND_USE_SSL')",
                "print('ok')",
            ]
        ),
        _production_env(
            REDIS_URL="rediss://default:secret@example.redis:6379",
            CELERY_BROKER_URL="redis://localhost:6379/0",
            CELERY_RESULT_BACKEND="redis://localhost:6379/1",
        ),
    )

    assert result.returncode == 0, result.stderr
    assert "ok" in result.stdout


def test_local_and_test_settings_do_not_require_sendgrid():
    env = os.environ.copy()
    env.update(
        {
            "PYTHONPATH": str(PROJECT_ROOT),
            "DJANGO_SETTINGS_MODULE": "interface.settings.development",
        }
    )
    env.pop("SENDGRID_API_KEY", None)
    env.pop("DEFAULT_FROM_EMAIL", None)
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "import interface.settings.development; import interface.settings.test; print('ok')",
        ],
        cwd=PROJECT_ROOT,
        env=env,
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    assert "ok" in result.stdout
