from datetime import timedelta
from unittest.mock import patch

import pytest
from django.test import override_settings

from domain.identity.verification import EmailVerificationToken
from infrastructure.identity.email_verification_nudge import was_recently_emailed
from infrastructure.identity.email_verification_sender import (
    DjangoEmailVerificationSender,
    build_email_verification_url,
)


@override_settings(FRONTEND_URL="https://app.example.test")
def test_build_email_verification_url_includes_signed_token():
    url = build_email_verification_url("signed-token")
    assert url == "https://app.example.test/auth/verify-email?token=signed-token"


@override_settings(FRONTEND_URL="", DEBUG=True)
def test_build_email_verification_url_requires_frontend_url():
    with pytest.raises(ValueError, match="FRONTEND_URL"):
        build_email_verification_url("signed-token")


@override_settings(
    FRONTEND_URL="https://app.example.test",
    EMAIL_VERIFICATION_TIMEOUT=timedelta(days=3),
    DEBUG=True,
)
def test_sender_passes_verify_link_instead_of_raw_token():
    sent = []

    def capture_delay(*, to, template, context):
        sent.append({"to": to, "template": template, "context": context})

    with patch(
        "infrastructure.identity.email_verification_sender.send_email_task.delay",
        capture_delay,
    ):
        DjangoEmailVerificationSender().send_email_verification(
            to="user@example.com",
            token=EmailVerificationToken("signed-token"),
        )

    assert len(sent) == 1
    payload = sent[0]
    assert payload["to"] == "user@example.com"
    assert payload["template"] == "email_verification"
    assert payload["context"]["verify_url"] == (
        "https://app.example.test/auth/verify-email?token=signed-token"
    )
    assert payload["context"]["expiration"] == "3 days"
    # The raw token must never ride in the email context on its own — it only
    # travels inside the verify_url link.
    assert set(payload["context"].keys()) == {"verify_url", "expiration"}
    # A successful dispatch counts toward the reminder-task cooldown.
    assert was_recently_emailed("user@example.com") is True
