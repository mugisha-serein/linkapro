import logging

from celery import shared_task

from infrastructure.adapters.marketplace_projection import (
    delete_vendor_from_marketplace,
    sync_vendor_payload_to_marketplace,
)
from interface.governance.marketplace_outbox import (
    deliver_marketplace_projection_outbox_event,
    retry_due_marketplace_projection_outbox_events,
)
from interface.governance.marketplace_reconciliation import (
    reconcile_marketplace_projection,
)

logger = logging.getLogger(__name__)


@shared_task(
    bind=True,
    max_retries=5,
    retry_backoff=True,
    retry_jitter=True,
    name="tasks.marketplace_sync.deliver_marketplace_projection_outbox_event_task",
)
def deliver_marketplace_projection_outbox_event_task(self, event_id: str) -> bool:
    try:
        return deliver_marketplace_projection_outbox_event(event_id)
    except Exception as exc:
        logger.warning(
            "marketplace_projection_outbox_retry_scheduled",
            extra={
                "event_id": event_id,
                "attempt": int(getattr(self.request, "retries", 0) or 0) + 1,
            },
            exc_info=True,
        )
        raise self.retry(exc=exc)


@shared_task(
    name="tasks.marketplace_sync.retry_due_marketplace_projection_outbox_events_task"
)
def retry_due_marketplace_projection_outbox_events_task(
    batch_size: int | None = None,
) -> dict:
    return retry_due_marketplace_projection_outbox_events(batch_size=batch_size)


@shared_task(name="tasks.marketplace_sync.reconcile_marketplace_projection_task")
def reconcile_marketplace_projection_task() -> dict:
    result = reconcile_marketplace_projection()
    return {
        "interfaceroved_complete_count": result.interfaceroved_complete_count,
        "fastapi_projection_count": result.fastapi_projection_count,
        "stale_projection_count": result.stale_projection_count,
        "deleted_stale_count": result.deleted_stale_count,
        "upsert_enqueued_count": result.upsert_enqueued_count,
        "dry_run": result.dry_run,
    }


def sync_vendor_listing_to_fastapi(
    vendor_id: str,
    business_name: str,
    category: str,
    description: str,
    service_area: str,
    cover_image_url: str | None = None,
    approval_status: str = "approved",
    is_verified: bool = True,
    starting_price: str | None = None,
    min_package_price: str | None = None,
    max_package_price: str | None = None,
    currency: str | None = None,
):
    return sync_vendor_payload_to_marketplace(
        vendor_id=vendor_id,
        business_name=business_name,
        category=category,
        description=description,
        service_area=service_area,
        cover_image_url=cover_image_url,
        approval_status=approval_status,
        is_verified=is_verified,
        starting_price=starting_price,
        min_package_price=min_package_price,
        max_package_price=max_package_price,
        currency=currency,
    )


def delete_vendor_listing_from_fastapi(vendor_id: str):
    return delete_vendor_from_marketplace(vendor_id)
