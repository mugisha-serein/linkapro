from dataclasses import dataclass


@dataclass(frozen=True)
class SearchVendorsQuery:
    query: str | None = None
    category: str | None = None
    location: str | None = None
    min_rating: float | None = None
    min_price: float | None = None
    max_price: float | None = None
    page: int = 1
    page_size: int = 20


@dataclass(frozen=True)
class GetVendorListingQuery:
    vendor_id: str  # UUID as string


@dataclass(frozen=True)
class GetVendorReviewsQuery:
    vendor_id: str
    page: int = 1
    page_size: int = 10
