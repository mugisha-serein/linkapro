"""Step-up grant verification port."""

from __future__ import annotations

import uuid
from typing import Protocol


class StepUpGrantVerifier(Protocol):
    def verify(self, grant: str, *, user_id: uuid.UUID, purpose: str) -> bool: ...

    def consume(self, grant: str, *, user_id: uuid.UUID, purpose: str) -> None: ...


__all__ = ["StepUpGrantVerifier"]
