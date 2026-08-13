import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from domain.vendors.inquiries.entity import Inquiry
from domain.vendors.packages.entity import ServicePackage
from domain.vendors.profile.entity import ServiceCategory, VendorProfile, VendorStatus
from domain.vendors.shared.aggregate import ConcurrentVendorUpdate
from infrastructure.repos.inquiries.django_repository import DjangoInquiryRepository
from infrastructure.repos.packages.django_repository import (
    DjangoServicePackageRepository,
)
from infrastructure.repos.profile.django_repository import DjangoVendorProfileRepository
from interface.identity.models import User
from interface.vendors.models import Inquiry as DjangoInquiry
from interface.vendors.models import VendorProfile as DjangoProfile

pytestmark = pytest.mark.django_db


class TestDjangoVendorProfileRepository:
    def test_save_and_retrieve(self):
        user = User.objects.create_user(email="v@test.com", password="p", role="vendor")
        repo = DjangoVendorProfileRepository()
        domain = VendorProfile(
            id=uuid.uuid4(),
            user_id=user.id,
            business_name="Test Biz",
            category=ServiceCategory.PHOTOGRAPHY,
            description="Professional event photography services.",
            service_area="area",
            contact_email="biz@test.com",
            contact_phone="+250788123456",
        )
        saved = repo.add(domain)
        assert saved.id == domain.id
        assert DjangoProfile.objects.count() == 1

        retrieved = repo.get_by_id(domain.id)
        assert retrieved is not None
        assert retrieved.business_name == "Test Biz"

    def test_get_by_user_id(self):
        user = User.objects.create_user(email="v@test.com", password="p", role="vendor")
        repo = DjangoVendorProfileRepository()
        domain = VendorProfile(
            id=uuid.uuid4(),
            user_id=user.id,
            business_name="Find Me",
            category=ServiceCategory.CATERING,
            description="Professional event catering services.",
            service_area="area",
            contact_email="biz@test.com",
            contact_phone="+250788123456",
        )
        repo.add(domain)
        found = repo.get_by_user_id(user.id)
        assert found is not None
        assert found.business_name == "Find Me"

    def test_list_by_status(self):
        user1 = User.objects.create_user(
            email="v1@test.com", password="p", role="vendor"
        )
        user2 = User.objects.create_user(
            email="v2@test.com", password="p", role="vendor"
        )
        repo = DjangoVendorProfileRepository()
        for i, user in enumerate([user1, user2]):
            repo.add(
                VendorProfile(
                    id=uuid.uuid4(),
                    user_id=user.id,
                    business_name=f"Biz{i}",
                    category=ServiceCategory.PHOTOGRAPHY,
                    description="Professional event photography services.",
                    service_area="a",
                    contact_email=f"b{i}@example.com",
                    contact_phone="+250788123456",
                    status=VendorStatus.PENDING_REVIEW,
                    created_at=datetime(2026, 8, 1, tzinfo=UTC),
                    updated_at=datetime(2026, 8, 2, tzinfo=UTC),
                    submitted_at=datetime(2026, 8, 2, tzinfo=UTC),
                )
            )
        pending = repo.list_by_status(VendorStatus.PENDING_REVIEW)
        assert pending.total == 2
        assert len(pending.items) == 2


class TestDjangoPortfolioImageRepository:
    def test_save_and_list(self):
        user = User.objects.create_user(email="v@test.com", password="p", role="vendor")
        vendor = DjangoProfile.objects.create(
            user=user,
            business_name="V",
            category="photography",
            description="Professional event photography services.",
            service_area="a",
            contact_email="e@example.com",
            contact_phone="+250788123456",
        )
        repo = DjangoInquiryRepository()
        inquiry = Inquiry(
            id=uuid.uuid4(),
            vendor_id=vendor.id,
            client_name="Client",
            client_email="c@test.com",
            client_phone=None,  # ✅ explicitly provide None
            message="Hi there, we need coverage.",
        )
        repo.add(inquiry)
        inquiries = repo.list_by_vendor(vendor.id)
        assert inquiries.total == 1
        assert len(inquiries.items) == 1
        assert inquiries.items[0].client_name == "Client"


class TestDjangoServicePackageRepository:
    def test_crud(self):
        user = User.objects.create_user(email="v@test.com", password="p", role="vendor")
        vendor = DjangoProfile.objects.create(
            user=user,
            business_name="V",
            category="photography",
            description="Detailed vendor description.",
            service_area="a",
            contact_email="e@t.com",
            contact_phone="1",
        )
        repo = DjangoServicePackageRepository()
        pkg = ServicePackage(
            id=uuid.uuid4(),
            vendor_id=vendor.id,
            name="Basic package",
            description="A standard package with clear event deliverables.",
            price=Decimal("1000.00"),
            currency="RWF",
        )
        saved = repo.add(pkg)
        assert saved.name == "Basic package"
        pkgs = repo.list_by_vendor(vendor.id)
        assert pkgs.total == 1
        assert len(pkgs.items) == 1
        repo.delete(saved.id)
        deleted = repo.get_by_id(saved.id)
        assert deleted is not None
        assert deleted.is_deleted is True
        assert deleted.is_active is False

    def test_concurrent_updates_allow_one_success(self):
        user = User.objects.create_user(
            email="v2@test.com", password="p", role="vendor"
        )
        vendor = DjangoProfile.objects.create(
            user=user,
            business_name="V",
            category="photography",
            description="Detailed vendor description.",
            service_area="a",
            contact_email="e2@t.com",
            contact_phone="1",
        )
        repo = DjangoServicePackageRepository()
        created = repo.add(
            ServicePackage(
                id=uuid.uuid4(),
                vendor_id=vendor.id,
                name="Basic package",
                description="A standard package with clear event deliverables.",
                price=Decimal("1000.00"),
                currency="RWF",
            )
        )
        first = repo.get_by_id(created.id)
        second = repo.get_by_id(created.id)

        first.update_details(name="Updated package")
        second.update_details(name="Second update")

        saved = repo.save(first, expected_version=created.version)
        assert saved.version == created.version + 1

        with pytest.raises(ConcurrentVendorUpdate):
            repo.save(second, expected_version=created.version)


class TestDjangoInquiryRepository:
    def test_add_persists_requester_user_id_when_present_and_leaves_legacy_null(self):
        user = User.objects.create_user(email="v@test.com", password="p", role="vendor")
        vendor = DjangoProfile.objects.create(
            user=user,
            business_name="V",
            category="photography",
            description="Professional event photography services.",
            service_area="a",
            contact_email="e@example.com",
            contact_phone="+250788123456",
        )
        repo = DjangoInquiryRepository()
        requester_user_id = uuid.uuid4()

        authenticated = repo.add(
            Inquiry(
                id=uuid.uuid4(),
                vendor_id=vendor.id,
                client_name="Client",
                client_email="c@test.com",
                message="Can you support our event?",
                requester_user_id=requester_user_id,
            )
        )
        legacy = repo.add(
            Inquiry(
                id=uuid.uuid4(),
                vendor_id=vendor.id,
                client_name="Legacy",
                client_email="legacy@test.com",
                message="Can you support our event?",
            )
        )

        assert authenticated.requester_user_id == requester_user_id
        assert legacy.requester_user_id is None
        assert (
            DjangoInquiry.objects.get(id=authenticated.id).requester_user_id
            == requester_user_id
        )
        assert DjangoInquiry.objects.get(id=legacy.id).requester_user_id is None

    def test_save_and_list(self):
        user = User.objects.create_user(email="v@test.com", password="p", role="vendor")
        vendor = DjangoProfile.objects.create(
            user=user,
            business_name="V",
            category="photography",
            description="Professional event photography services.",
            service_area="a",
            contact_email="e@example.com",
            contact_phone="+250788123456",
        )
        repo = DjangoInquiryRepository()
        inquiry = Inquiry(
            id=uuid.uuid4(),
            vendor_id=vendor.id,
            client_name="Client",
            client_email="c@test.com",
            message="Hi there, we need coverage.",
        )
        repo.add(inquiry)
        inquiries = repo.list_by_vendor(vendor.id)
        assert inquiries.total == 1
        assert len(inquiries.items) == 1
        assert inquiries.items[0].client_name == "Client"
