import uuid
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal

from domain.shared.utils import utc_now


@dataclass
class VendorListing:
    """Read‑only projection of a vendor for marketplace search."""

    id: uuid.UUID
    vendor_id: uuid.UUID  # reference to VendorProfile
    business_name: str
    category: str
    description: str
    service_area: str
    cover_image_url: str | None
    average_rating: float = 0.0
    total_reviews: int = 0
    is_verified: bool = False
    starting_price: Decimal | None = None
    min_package_price: Decimal | None = None
    max_package_price: Decimal | None = None
    currency: str | None = None
    created_at: datetime = field(default_factory=utc_now)
    updated_at: datetime = field(default_factory=utc_now)


@dataclass
class Review:
    id: uuid.UUID
    vendor_id: uuid.UUID
    author_user_id: uuid.UUID
    rating: int  # 1-5
    comment: str | None
    is_verified_purchase: bool = False
    created_at: datetime = field(default_factory=utc_now)

    def __post_init__(self):
        if not 1 <= self.rating <= 5:
            raise ValueError("Rating must be between 1 and 5")
