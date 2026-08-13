import uuid

import pytest

from decimal import Decimal

from infrastructure.repos.packages.django_repository import (
    DjangoServicePackageRepository,
)
from interface.identity.models import User
from interface.vendors.models import ServicePackage as DjangoPackage
from interface.vendors.models import VendorProfile as DjangoVendor

pytestmark = pytest.mark.django_db


def _vendor() -> DjangoVendor:
    user = User.objects.create_user(
        email=f"vendor-{uuid.uuid4().hex}@example.com",
        password="p",
        role="vendor",
    )
    return DjangoVendor.objects.create(
        user=user,
        business_name="Package Delete Vendor",
        category="photography",
        description="Professional event photography services.",
        service_area="Kigali",
        contact_email="vendor@example.com",
        contact_phone="+250700000000",
        status="approved",
    )


def test_delete_marks_package_inactive_deleted_and_records_deleter():
    vendor = _vendor()
    package = DjangoPackage.objects.create(
        vendor=vendor,
        name="Standard package",
        description="A standard package with clear event deliverables.",
        price=Decimal("5000.00"),
        currency="RWF",
        package_tier="standard",
        approval_status="approved",
        is_active=True,
    )
    deleted_by = User.objects.create_user(
        email=f"deleter-{uuid.uuid4().hex}@example.com", password="p", role="admin"
    )

    deleted = DjangoServicePackageRepository().delete(
        package.id, deleted_by_id=deleted_by.id
    )

    assert deleted is not None
    assert deleted.id == package.id
    assert deleted.is_active is False
    assert deleted.is_deleted is True
    assert deleted.deleted_at is not None

    model = DjangoPackage.all_objects.get(id=package.id)
    assert model.is_active is False
    assert model.is_deleted is True
    assert model.deleted_at is not None
    assert model.deleted_by_id == deleted_by.id
