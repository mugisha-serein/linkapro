from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal


@dataclass(frozen=True)
class VendorListingDTO:
    id: str
    business_name: str
    category: str
    description: str
    service_area: str
    cover_image_url: str | None
    average_rating: float
    total_reviews: int
    is_verified: bool
    starting_price: Decimal | None = None
    min_package_price: Decimal | None = None
    max_package_price: Decimal | None = None
    currency: str | None = None


@dataclass(frozen=True)
class ReviewDTO:
    id: str
    vendor_id: str
    author_user_id: str
    rating: int
    comment: str | None
    created_at: datetime


@dataclass(frozen=True)
class SearchResultDTO:
    items: list[VendorListingDTO]
    total: int
    page: int
    page_size: int
    total_pages: int
