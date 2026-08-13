import uuid
from datetime import UTC, datetime
from unittest.mock import Mock

import pytest

from domain.vendors.profile.entity import ServiceCategory, VendorProfile, VendorStatus
from infrastructure.repos.profile.django_repository import DjangoVendorProfileRepository
from interface.identity.models import User

pytestmark = pytest.mark.django_db(transaction=True)


def _create_vendor_user() -> User:
    return User.objects.create(
        email=f"vendor-{uuid.uuid4().hex}@example.com",
        first_name="Vendor",
        last_name="User",
        role="vendor",
        is_active=True,
        is_verified=True,
    )


def _profile_for(
    user: User, *, status: VendorStatus = VendorStatus.APPROVED
) -> VendorProfile:
    return VendorProfile(
        id=uuid.uuid4(),
        user_id=user.id,
        business_name="Projection Ready Vendor",
        category=ServiceCategory.PHOTOGRAPHY,
        description="Professional photography services for weddings and events.",
        service_area="Kigali, Rwanda",
        contact_email="vendor@example.com",
        contact_phone="+250700000000",
        status=status,
        created_at=datetime(2026, 8, 1, tzinfo=UTC),
        updated_at=datetime(2026, 8, 3, tzinfo=UTC),
        submitted_at=datetime(2026, 8, 2, tzinfo=UTC),
        approved_at=datetime(2026, 8, 3, tzinfo=UTC),
    )


def test_save_schedules_marketplace_projection_sync(monkeypatch):
    repo = DjangoVendorProfileRepository()
    enqueue_mock = Mock()
    monkeypatch.setattr(
        "infrastructure.repos.profile.django_repository.enqueue_vendor_projection",
        enqueue_mock,
    )

    saved = repo.add(_profile_for(_create_vendor_user(), status=VendorStatus.APPROVED))

    assert saved.status == VendorStatus.APPROVED
    enqueue_mock.assert_called_once()
    call_args = enqueue_mock.call_args
    assert call_args.kwargs == {"reason": "vendor_repository_created"}
    assert call_args.args[0].id == saved.id


def test_delete_schedules_marketplace_projection_delete(monkeypatch):
    repo = DjangoVendorProfileRepository()
    delete_mock = Mock()
    monkeypatch.setattr(
        "infrastructure.repos.profile.django_repository.enqueue_vendor_delete_projection",
        delete_mock,
    )
    saved = repo.add(_profile_for(_create_vendor_user(), status=VendorStatus.APPROVED))

    repo.delete(saved.id)

    delete_mock.assert_called_once()
    assert delete_mock.call_args.args[0] == saved.id
    assert delete_mock.call_args.kwargs == {"reason": "vendor_repository_deleted"}
