from __future__ import annotations

import uuid
from typing import Protocol

from application.vendors.analytics.dtos import (
    VendorActivityDTO,
    VendorAnalyticsDTO,
    VendorDashboardSummaryDTO,
    VendorPortfolioQualityTrendDTO,
    VendorViewsTrendPointDTO,
    VendorVisibilityTrendDTO,
)
from application.vendors.packages.dtos import ServicePackageDTO
from application.vendors.shared.dtos import PageDTO
from domain.vendors.shared.pagination import PageRequest


class VendorReadPort(Protocol):
    def list_service_packages(
        self, vendor_id: uuid.UUID, page: PageRequest
    ) -> PageDTO[ServicePackageDTO]: ...

    def dashboard_summary(self, vendor_id: uuid.UUID) -> VendorDashboardSummaryDTO: ...

    def analytics(self, vendor_id: uuid.UUID) -> VendorAnalyticsDTO: ...

    def recent_activity(
        self, vendor_id: uuid.UUID, page: PageRequest
    ) -> PageDTO[VendorActivityDTO]: ...

    def total_views_trend(
        self, vendor_id: uuid.UUID, months: int = 6
    ) -> tuple[VendorViewsTrendPointDTO, ...]: ...

    def visibility_trend(
        self, vendor_id: uuid.UUID, months: int = 6
    ) -> VendorVisibilityTrendDTO: ...

    def portfolio_quality_trend(
        self, vendor_id: uuid.UUID
    ) -> VendorPortfolioQualityTrendDTO: ...
