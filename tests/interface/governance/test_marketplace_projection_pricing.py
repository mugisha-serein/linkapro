import uuid

import pytest
from django.utils import timezone

from interface.governance.marketplace_outbox import enqueue_vendor_projection
from interface.governance.models import MarketplaceProjectionOutbox
from interface.identity.models import User
from interface.vendors.models import ServicePackage, VendorProfile

pytestmark = pytest.mark.django_db


def create_approved_vendor():
    user = User.objects.create_user(
        email=f"vendor-{uuid.uuid4()}@example.com", password="pass", role="vendor"
    )
    return VendorProfile.objects.create(
        user=user,
        business_name="Projection Pricing Vendor",
        category=VendorProfile.Category.PHOTOGRAPHY,
        description="A complete public vendor profile.",
        service_area="Kigali",
        contact_email="vendor@example.com",
        contact_phone="+250788000000",
        status=VendorProfile.Status.APPROVED,
        approved_at=timezone.now(),
    )


def test_projection_pricing_uses_only_approved_active_packages(monkeypatch):
    monkeypatch.setattr(
        "tasks.marketplace_sync.deliver_marketplace_projection_outbox_event_task.delay",
        lambda event_id: None,
    )
    vendor = create_approved_vendor()
    ServicePackage.objects.create(
        vendor=vendor,
        name="Rejected Package",
        description="Rejected package should never affect public pricing.",
        price="5000.00",
        currency="RWF",
        approval_status=ServicePackage.ApprovalStatus.REJECTED,
        rejection_reason="Missing deliverables detail.",
        is_active=False,
    )
    ServicePackage.objects.create(
        vendor=vendor,
        name="Inactive Approved Package",
        description="Inactive package should never affect public pricing.",
        price="7500.00",
        currency="RWF",
        approval_status=ServicePackage.ApprovalStatus.APPROVED,
        last_approved_at=timezone.now(),
        is_active=False,
    )
    ServicePackage.objects.create(
        vendor=vendor,
        name="Standard Package",
        description="Approved active package should affect pricing.",
        price="10000.00",
        currency="RWF",
        approval_status=ServicePackage.ApprovalStatus.APPROVED,
        last_approved_at=timezone.now(),
        is_active=True,
    )
    ServicePackage.objects.create(
        vendor=vendor,
        name="Gold Package",
        description="Approved active package should affect pricing.",
        price="45000.00",
        currency="RWF",
        approval_status=ServicePackage.ApprovalStatus.APPROVED,
        last_approved_at=timezone.now(),
        is_active=True,
    )

    event = enqueue_vendor_projection(vendor, reason="pricing_projection")

    assert event.event_type == MarketplaceProjectionOutbox.EventType.UPSERT_VENDOR
    assert event.payload["starting_price"] == "10000.00"
    assert event.payload["min_package_price"] == "10000.00"
    assert event.payload["max_package_price"] == "45000.00"
    assert event.payload["currency"] == "RWF"


def test_projection_pricing_is_empty_when_vendor_has_no_approved_active_packages(
    monkeypatch,
):
    monkeypatch.setattr(
        "tasks.marketplace_sync.deliver_marketplace_projection_outbox_event_task.delay",
        lambda event_id: None,
    )
    vendor = create_approved_vendor()
    ServicePackage.objects.create(
        vendor=vendor,
        name="Waiting Package",
        description="Waiting package should not be public yet.",
        price="9000.00",
        currency="RWF",
        approval_status=ServicePackage.ApprovalStatus.WAITING_APPROVAL,
        is_active=False,
    )

    event = enqueue_vendor_projection(vendor, reason="pricing_projection")

    assert event.payload["starting_price"] is None
    assert event.payload["min_package_price"] is None
    assert event.payload["max_package_price"] is None
    assert event.payload["currency"] is None


def test_projection_payload_includes_safe_cover_image_url(monkeypatch):
    monkeypatch.setattr(
        "tasks.marketplace_sync.deliver_marketplace_projection_outbox_event_task.delay",
        lambda event_id: None,
    )
    vendor = create_approved_vendor()
    vendor.cover_image_url = "https://cdn.example.com/vendor-cover.jpg"
    vendor.save(update_fields=["cover_image_url", "updated_at"])

    event = enqueue_vendor_projection(vendor, reason="cover_projection")

    assert event.event_type == MarketplaceProjectionOutbox.EventType.UPSERT_VENDOR
    assert (
        event.payload["cover_image_url"] == "https://cdn.example.com/vendor-cover.jpg"
    )


def test_projection_payload_omits_private_cover_image_url(monkeypatch):
    monkeypatch.setattr(
        "tasks.marketplace_sync.deliver_marketplace_projection_outbox_event_task.delay",
        lambda event_id: None,
    )
    vendor = create_approved_vendor()
    vendor.cover_image_url = "/media/vendor-cover.jpg"
    vendor.save(update_fields=["cover_image_url", "updated_at"])

    event = enqueue_vendor_projection(vendor, reason="cover_projection")

    assert event.payload["cover_image_url"] is None
