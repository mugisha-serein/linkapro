import uuid
from dataclasses import dataclass


@dataclass(frozen=True)
class UpdateVendorListingCommand:
    vendor_id: uuid.UUID
    business_name: str | None = None
    category: str | None = None
    description: str | None = None
    service_area: str | None = None
    cover_image_url: str | None = None


@dataclass(frozen=True)
class PostReviewCommand:
    vendor_id: uuid.UUID
    author_user_id: uuid.UUID
    rating: int
    comment: str | None = None
