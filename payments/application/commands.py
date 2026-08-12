"""Command objects for payment write operations."""

from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

from payments.domain.enums import PaymentEnv, PaymentMethod
from payments.domain.value_objects import Money


@dataclass(frozen=True)
class InitiatePaymentCommand:
    user_id: UUID
    amount: Money
    method: PaymentMethod
    idempotency_key: str
    redirect_base_url: str
    customer_email: str
    customer_name: str | None = None
    context_reference: str | None = None
    metadata: dict[str, Any] | None = None
    environment: PaymentEnv = PaymentEnv.TEST


@dataclass(frozen=True)
class ProcessWebhookCommand:
    event_id: str
    event_type: str
    payload: dict[str, Any]
    headers: dict[str, str]
    now: datetime
    encrypted_payload: str | None = None


@dataclass(frozen=True)
class ExpireStalePaymentsCommand:
    now: datetime  # Injected for testability


@dataclass(frozen=True)
class RequestRefundCommand:
    payment_reference: str
    requested_by: UUID
    reason: str | None = None
    now: datetime = None  # Optional; if not provided, handler uses utc_now()
