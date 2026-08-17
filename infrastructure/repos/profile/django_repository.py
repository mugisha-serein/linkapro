import logging
import uuid

from django.core.exceptions import ObjectDoesNotExist
from django.db import IntegrityError, transaction
from django.db.models import F

from application.vendors.errors import DuplicateVendorProfile
from domain.vendors.profile.entity import ServiceCategory, VendorStatus
from domain.vendors.profile.entity import VendorProfile as DomainProfile
from domain.vendors.profile.interfaces import IVendorProfileRepository
from domain.vendors.shared.aggregate import ConcurrentVendorUpdate, VendorDomainError
from domain.vendors.shared.pagination import Page, PageRequest
from infrastructure.repos.exceptions import RepositoryNotFoundError
from interface.governance.marketplace_outbox import (
    enqueue_vendor_delete_projection,
    enqueue_vendor_projection,
)
from interface.identity.models import User
from interface.vendors.models import VendorProfile as DjangoProfile

logger = logging.getLogger(__name__)


class DjangoVendorProfileRepository(IVendorProfileRepository):
    def add(self, domain: DomainProfile) -> DomainProfile:
        user = self._get_user(domain.user_id)
        try:
            with transaction.atomic():
                obj = DjangoProfile.objects.create(
                    id=domain.id,
                    user=user,
                    business_name=domain.business_name,
                    category=domain.category.value,
                    description=domain.description,
                    service_area=domain.service_area,
                    contact_email=domain.contact_email,
                    contact_phone=domain.contact_phone,
                    custom_category=domain.custom_category,
                    website=domain.website,
                    profile_image_url=domain.profile_image_url,
                    profile_image_public_id=domain.profile_image_public_id,
                    cover_image_url=domain.cover_image_url,
                    cover_image_public_id=domain.cover_image_public_id,
                    status=domain.status.value,
                    submitted_at=domain.submitted_at,
                    approved_at=domain.approved_at,
                    rejected_at=domain.rejected_at,
                    rejection_reason=domain.rejection_reason,
                    version=domain.version,
                    created_at=domain.created_at,
                    updated_at=domain.updated_at,
                )
                enqueue_vendor_projection(obj, reason="vendor_repository_created")
                return self._to_domain(obj)
        except IntegrityError as exc:
            raise DuplicateVendorProfile() from exc

    def get_by_id(self, vendor_id: uuid.UUID) -> DomainProfile | None:
        try:
            return self._to_domain(
                DjangoProfile.objects.select_related("user").get(id=vendor_id)
            )
        except ObjectDoesNotExist:
            return None

    def get_by_user_id(self, user_id: uuid.UUID) -> DomainProfile | None:
        try:
            return self._to_domain(
                DjangoProfile.objects.select_related("user").get(user_id=user_id)
            )
        except ObjectDoesNotExist:
            return None

    def list_by_status(
        self, status: VendorStatus, page: PageRequest | None = None
    ) -> Page[DomainProfile]:
        page = page or PageRequest()
        queryset = (
            DjangoProfile.objects.filter(status=status.value)
            .select_related("user")
            .order_by("-created_at", "id")
        )
        total = queryset.count()
        objs = list(queryset[page.offset : page.offset + page.limit])
        return Page(
            items=[self._to_domain(o) for o in objs],
            total=total,
            limit=page.limit,
            offset=page.offset,
        )

    def save(self, domain: DomainProfile, *, expected_version: int) -> DomainProfile:
        self._get_user(domain.user_id)
        with transaction.atomic():
            updated = DjangoProfile.objects.filter(
                id=domain.id,
                user_id=domain.user_id,
                version=expected_version,
            ).update(
                business_name=domain.business_name,
                category=domain.category.value,
                description=domain.description,
                service_area=domain.service_area,
                contact_email=domain.contact_email,
                contact_phone=domain.contact_phone,
                custom_category=domain.custom_category,
                website=domain.website,
                profile_image_url=domain.profile_image_url,
                profile_image_public_id=domain.profile_image_public_id,
                cover_image_url=domain.cover_image_url,
                cover_image_public_id=domain.cover_image_public_id,
                status=domain.status.value,
                submitted_at=domain.submitted_at,
                approved_at=domain.approved_at,
                rejected_at=domain.rejected_at,
                rejection_reason=domain.rejection_reason,
                version=F("version") + 1,
                updated_at=domain.updated_at,
            )
            if updated != 1:
                raise ConcurrentVendorUpdate(
                    "Vendor profile was updated or ownership no longer matches.",
                    field_errors={
                        "version": ["Vendor profile was updated by another request."]
                    },
                )
            obj = DjangoProfile.objects.select_related("user").get(
                id=domain.id, user_id=domain.user_id
            )
            enqueue_vendor_projection(obj, reason="vendor_repository_saved")
            return self._to_domain(obj)

    def delete(self, vendor_id: uuid.UUID) -> None:
        with transaction.atomic():
            deleted, _ = DjangoProfile.objects.filter(id=vendor_id).delete()
            if deleted:
                enqueue_vendor_delete_projection(
                    vendor_id, reason="vendor_repository_deleted"
                )

    def _get_user(self, user_id: uuid.UUID):
        try:
            return User.objects.get(id=user_id)
        except User.DoesNotExist as exc:
            raise RepositoryNotFoundError("User not found") from exc

    def _to_domain(self, model: DjangoProfile) -> DomainProfile:
        status = VendorStatus(model.status)
        submitted_at = model.submitted_at
        approved_at = model.approved_at
        rejected_at = model.rejected_at
        rejection_reason = model.rejection_reason

        if status == VendorStatus.DRAFT:
            # A draft cannot carry lifecycle metadata (domain invariant). Rows
            # written before the model's save() aligned with the domain (or
            # written via bulk_update/raw SQL) may still contain leftover
            # timestamps; drop them so reads never crash on a stored draft.
            submitted_at = approved_at = rejected_at = None
            rejection_reason = None
        elif submitted_at is None:
            # The domain requires submitted_at for every non-draft status.
            # Legacy rows (e.g. a profile created directly as rejected) may
            # lack it; derive it from the latest lifecycle event instead of
            # failing the read.
            submitted_at = rejected_at or approved_at or model.created_at
            if model.created_at and submitted_at < model.created_at:
                submitted_at = model.created_at

        lifecycle_values = [
            value for value in (submitted_at, approved_at, rejected_at) if value
        ]
        updated_at = model.updated_at
        if lifecycle_values and updated_at and max(lifecycle_values) > updated_at:
            updated_at = max(lifecycle_values)
        try:
            return DomainProfile.rehydrate(
                id=model.id,
                user_id=model.user_id,
                business_name=model.business_name,
                category=ServiceCategory(model.category),
                description=model.description,
                service_area=model.service_area,
                contact_email=model.contact_email,
                contact_phone=model.contact_phone,
                custom_category=model.custom_category,
                website=model.website,
                profile_image_url=model.profile_image_url,
                profile_image_public_id=model.profile_image_public_id,
                cover_image_url=model.cover_image_url,
                cover_image_public_id=model.cover_image_public_id,
                status=status,
                submitted_at=submitted_at,
                approved_at=approved_at,
                rejected_at=rejected_at,
                rejection_reason=rejection_reason,
                version=model.version,
                created_at=model.created_at,
                updated_at=updated_at,
            )
        except VendorDomainError:
            logger.exception(
                "VendorProfile strict hydration failed.",
                extra={"vendor_id": str(model.id)},
            )
            raise
