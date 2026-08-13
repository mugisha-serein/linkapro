import uuid
from datetime import UTC, datetime

import pytest

from domain.vendors.portfolio.entity import PortfolioImage
from infrastructure.repos.portfolio.django_repository import (
    DjangoPortfolioImageRepository,
)
from interface.identity.models import User
from interface.vendors.models import PortfolioImage as DjangoImage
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
        business_name="Soft Delete Vendor",
        category="photography",
        description="Professional event photography services.",
        service_area="Kigali",
        contact_email="vendor@example.com",
        contact_phone="+250700000000",
        status="approved",
    )


def _domain_image(vendor: DjangoVendor, *, is_deleted: bool = False) -> PortfolioImage:
    return PortfolioImage(
        id=uuid.uuid4(),
        vendor_id=vendor.id,
        public_id="portfolio/image",
        secure_url="https://cdn.example.test/image.jpg",
        caption="Original caption",
        order=1,
        is_deleted=is_deleted,
        is_active=not is_deleted,
        deleted_at=datetime(2026, 1, 1, tzinfo=UTC) if is_deleted else None,
    )


def test_save_uses_all_objects_so_soft_deleted_images_are_updated():
    vendor = _vendor()
    repo = DjangoPortfolioImageRepository()
    created = repo.add(_domain_image(vendor))

    # Soft delete through the model, then update through the repository.
    DjangoImage.all_objects.filter(id=created.id).update(
        is_active=False,
        is_deleted=True,
        deleted_by_id=None,
    )
    updated_domain = PortfolioImage(
        id=created.id,
        vendor_id=vendor.id,
        public_id="portfolio/updated-image",
        secure_url="https://cdn.example.test/updated.jpg",
        caption="Updated caption",
        order=2,
        is_deleted=True,
        is_active=False,
        deleted_at=datetime(2026, 1, 2, tzinfo=UTC),
    )

    saved = repo.save(updated_domain, expected_version=created.version)

    assert saved.id == created.id
    assert saved.public_id == "portfolio/updated-image"
    model = DjangoImage.all_objects.get(id=created.id)
    assert model.public_id == "portfolio/updated-image"
    assert model.is_deleted is True


def test_delete_marks_portfolio_image_inactive_deleted_and_records_deleter():
    vendor = _vendor()
    repo = DjangoPortfolioImageRepository()
    created = repo.add(_domain_image(vendor))
    deleted_by = User.objects.create_user(
        email=f"deleter-{uuid.uuid4().hex}@example.com", password="p", role="admin"
    )

    repo.delete(created.id, deleted_by_id=deleted_by.id)

    model = DjangoImage.all_objects.get(id=created.id)
    assert model.is_active is False
    assert model.is_deleted is True
    assert model.deleted_at is not None
    assert model.deleted_by_id == deleted_by.id
