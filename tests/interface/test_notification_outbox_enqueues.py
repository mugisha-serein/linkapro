import uuid
from unittest.mock import patch

import pytest
from django.utils import timezone

from interface.documents.models import DocumentDomainEventOutbox, ExportJob
from interface.events.models import Event
from interface.identity.models import IdentityDomainEventOutbox, User
from interface.vendors.models import Inquiry, VendorDomainEventOutbox, VendorProfile
from tasks.document_domain_events import publish_document_domain_event
from tasks.identity_domain_events import publish_identity_domain_event
from tasks.vendor_domain_events import publish_vendor_domain_event

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize(
    ("domain", "event_type", "expected_template"),
    [
        ("vendor", "VendorSubmittedForReview", "vendor_submitted_for_review"),
        ("vendor", "VendorApproved", "vendor_approved"),
        ("vendor", "VendorRejected", "vendor_rejected"),
        ("vendor", "VendorSuspended", "vendor_suspended"),
        ("vendor", "VendorReinstated", "vendor_reinstated"),
        ("vendor", "VendorProfileUpdated", "vendor_profile_updated"),
        ("vendor", "InquiryReceived", "inquiry_received"),
        ("document", "ExportCompleted", "export_completed"),
        ("identity", "UserPasswordChanged", "password_changed_confirmation"),
        ("identity", "UserTwoFactorEnabled", "two_factor_enabled_confirmation"),
        ("identity", "UserTwoFactorDisabled", "two_factor_disabled_confirmation"),
        ("identity", "UserTwoFactorReplaced", "two_factor_replaced_confirmation"),
    ],
)
def test_send_email_task_is_enqueued_for_each_mapped_event_type(
    domain,
    event_type,
    expected_template,
    settings,
):
    settings.FRONTEND_URL = "https://linkapro.test"

    with patch("tasks.notifications.send_email_task.delay") as delay:
        if domain == "vendor":
            event = _vendor_event(event_type)
            assert publish_vendor_domain_event(event.id) is True
            expected_to = "vendor@example.com"
        elif domain == "document":
            event = _document_event(event_type)
            assert publish_document_domain_event(event.id) is True
            expected_to = "planner@example.com"
        else:
            event = _identity_event(event_type)
            assert publish_identity_domain_event(event.id) is True
            expected_to = "identity@example.com"

        delay.assert_called_once()
        payload = delay.call_args.kwargs

    assert payload["to"] == expected_to
    assert payload["template"] == expected_template
    assert payload["context"]["cta_url"]
    _assert_context_shape(event_type, payload["context"])


def test_user_email_changed_enqueues_old_and_new_address_notifications(settings):
    """An email change alerts the previous address and mails the new one a
    verification link (built from the challenge id carried on the event)."""
    settings.FRONTEND_URL = "https://linkapro.test"
    user = User.objects.create_user(
        email="identity@example.com",
        password="pass",
        first_name="Identity",
        last_name="User",
        role="planner",
    )
    challenge_id = uuid.uuid4()
    event = IdentityDomainEventOutbox.objects.create(
        event_id=uuid.uuid4(),
        aggregate_id=user.id,
        aggregate_version=1,
        event_type="UserEmailChanged",
        occurred_at=timezone.now(),
        payload={
            "user_id": str(user.id),
            "previous_email": "old@example.com",
            "new_email": "new@example.com",
            "verification_challenge_id": str(challenge_id),
        },
    )

    with patch("tasks.notifications.send_email_task.delay") as delay:
        assert publish_identity_domain_event(event.id) is True

    assert delay.call_count == 2
    calls = [call.kwargs for call in delay.call_args_list]
    by_to = {call["to"]: call for call in calls}

    old_call = by_to["old@example.com"]
    assert old_call["template"] == "email_changed_confirmation"
    assert old_call["context"]["previous_email"] == "old@example.com"
    assert old_call["context"]["new_email"] == "new@example.com"
    assert old_call["context"]["cta_url"]

    new_call = by_to["new@example.com"]
    assert new_call["template"] == "email_change_verification"
    assert new_call["context"]["email"] == "new@example.com"
    verify_url = new_call["context"]["verify_url"]
    assert verify_url.startswith("https://linkapro.test/auth/verify-email?token=")
    # The token is a signed JWT whose payload carries the challenge id.
    import base64
    import json

    raw_token = verify_url.partition("token=")[2]
    payload_b64 = raw_token.split(".")[1]
    payload_b64 += "=" * (-len(payload_b64) % 4)
    claims = json.loads(base64.urlsafe_b64decode(payload_b64))
    assert str(claims["challenge_id"]) == str(challenge_id)
    assert new_call["context"].get("expiration")


def test_user_email_changed_without_challenge_only_alerts_previous_address(settings):
    """Provider-driven reconciliations (no challenge) do not mail the new
    address a verification link — the address is already verified."""
    settings.FRONTEND_URL = "https://linkapro.test"
    user = User.objects.create_user(
        email="identity@example.com",
        password="pass",
        first_name="Identity",
        last_name="User",
        role="planner",
    )
    event = IdentityDomainEventOutbox.objects.create(
        event_id=uuid.uuid4(),
        aggregate_id=user.id,
        aggregate_version=1,
        event_type="UserEmailChanged",
        occurred_at=timezone.now(),
        payload={
            "user_id": str(user.id),
            "previous_email": "old@example.com",
            "new_email": "new@example.com",
        },
    )

    with patch("tasks.notifications.send_email_task.delay") as delay:
        assert publish_identity_domain_event(event.id) is True

    assert delay.call_count == 1
    payload = delay.call_args.kwargs
    assert payload["to"] == "old@example.com"
    assert payload["template"] == "email_changed_confirmation"


def _vendor_event(event_type: str) -> VendorDomainEventOutbox:
    user = User.objects.create_user(
        email=f"{uuid.uuid4().hex}@vendor-user.example",
        password="pass",
        first_name="Vendor",
        last_name="User",
        role="vendor",
    )
    vendor = VendorProfile.objects.create(
        user=user,
        business_name="Kigali Events",
        category=VendorProfile.Category.PHOTOGRAPHY,
        description="A complete vendor description.",
        service_area="Kigali",
        contact_email="vendor@example.com",
        contact_phone="+250788123456",
        status=VendorProfile.Status.PENDING_REVIEW,
    )
    payload = {"vendor_id": str(vendor.id)}
    if event_type in {"VendorRejected", "VendorSuspended"}:
        payload["reason"] = "Needs an update."
    if event_type == "InquiryReceived":
        inquiry = Inquiry.objects.create(
            vendor=vendor,
            client_name="Aline",
            client_email="aline@example.com",
            message="Please share availability.",
        )
        payload["inquiry_id"] = str(inquiry.id)
    return VendorDomainEventOutbox.objects.create(
        event_id=uuid.uuid4(),
        aggregate_id=vendor.id,
        aggregate_version=1,
        event_type=event_type,
        occurred_at=timezone.now(),
        payload=payload,
    )


def _document_event(event_type: str) -> DocumentDomainEventOutbox:
    user = User.objects.create_user(
        email="planner@example.com",
        password="pass",
        first_name="Planning",
        last_name="User",
        role="planner",
    )
    event = Event.objects.create(
        planner=user,
        name="Wedding",
        event_type="wedding",
        event_date=timezone.now().date(),
    )
    job = ExportJob.objects.create(
        event=event,
        requested_by=user,
        export_type=ExportJob.ExportType.TIMELINE,
        status=ExportJob.Status.COMPLETED,
        file_url="https://cdn.example.com/timeline.pdf",
    )
    return DocumentDomainEventOutbox.objects.create(
        event_id=uuid.uuid4(),
        aggregate_id=job.id,
        aggregate_version=0,
        event_type=event_type,
        occurred_at=timezone.now(),
        payload={"job_id": str(job.id)},
    )


def _identity_event(event_type: str) -> IdentityDomainEventOutbox:
    user = User.objects.create_user(
        email="identity@example.com",
        password="pass",
        first_name="Identity",
        last_name="User",
        role="planner",
    )
    payload = {"user_id": str(user.id)}
    if event_type == "UserEmailChanged":
        payload.update(
            {
                "previous_email": "identity@example.com",
                "new_email": "identity@example.com",
            }
        )
    return IdentityDomainEventOutbox.objects.create(
        event_id=uuid.uuid4(),
        aggregate_id=user.id,
        aggregate_version=0,
        event_type=event_type,
        occurred_at=timezone.now(),
        payload=payload,
    )


def _assert_context_shape(event_type: str, context: dict) -> None:
    if event_type == "InquiryReceived":
        assert set(context) == {"business_name", "client_name", "cta_url"}
        assert context["client_name"] == "Aline"
    elif event_type.startswith("Vendor"):
        assert {"business_name", "cta_url"} <= set(context)
        if event_type in {"VendorRejected", "VendorSuspended"}:
            assert context["reason"] == "Needs an update."
    elif event_type == "UserEmailChanged":
        assert set(context) == {"previous_email", "new_email", "cta_url"}
        assert context["previous_email"] == "identity@example.com"
        assert context["new_email"] == "identity@example.com"
    elif event_type.startswith("User"):
        assert set(context) == {"email", "cta_url"}
        assert context["email"] == "identity@example.com"
    else:
        assert set(context) == {"event_name", "export_type", "file_url", "cta_url"}
        assert context["event_name"] == "Wedding"
