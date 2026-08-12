import uuid
from abc import ABC, abstractmethod
from decimal import Decimal

from .entities import Review, VendorListing


class IVendorListingRepository(ABC):
    @abstractmethod
    async def get_by_vendor_id(self, vendor_id: uuid.UUID) -> VendorListing | None: ...

    @abstractmethod
    async def search(
        self,
        query: str | None = None,
        category: str | None = None,
        location: str | None = None,
        min_rating: float | None = None,
        min_price: Decimal | None = None,
        max_price: Decimal | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> tuple[list[VendorListing], int]: ...  # returns (items, total_count)

    @abstractmethod
    async def save(self, listing: VendorListing) -> VendorListing: ...

    @abstractmethod
    async def delete(self, vendor_id: uuid.UUID) -> None: ...


class IReviewRepository(ABC):
    @abstractmethod
    async def get_by_id(self, review_id: uuid.UUID) -> Review | None: ...

    @abstractmethod
    async def list_by_vendor(
        self, vendor_id: uuid.UUID, limit: int = 20, offset: int = 0
    ) -> list[Review]: ...

    @abstractmethod
    async def save(self, review: Review) -> Review: ...

    @abstractmethod
    async def delete(self, review_id: uuid.UUID) -> None: ...

    @abstractmethod
    async def get_average_rating(self, vendor_id: uuid.UUID) -> float: ...
