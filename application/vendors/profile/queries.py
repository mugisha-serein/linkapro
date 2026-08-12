from __future__ import annotations

import uuid
from dataclasses import dataclass

from application.vendors.shared.commands import AuthenticatedActor
from application.vendors.shared.queries import _coerce_actor, _coerce_uuid


@dataclass(frozen=True)
class GetVendorQuery:
    actor: AuthenticatedActor
    vendor_id: uuid.UUID

    def __post_init__(self) -> None:
        object.__setattr__(self, "actor", _coerce_actor(self.actor))
        object.__setattr__(self, "vendor_id", _coerce_uuid(self.vendor_id, "vendor_id"))


@dataclass(frozen=True)
class GetVendorOnboardingStateQuery:
    actor: AuthenticatedActor

    def __post_init__(self) -> None:
        object.__setattr__(self, "actor", _coerce_actor(self.actor))
