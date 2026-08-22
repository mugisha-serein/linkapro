"""Infrastructure event dispatching and outbox implementations.

Dispatchers:
    EventDispatcher              → Django signal-based event dispatch
    EventOutboxDispatcher        → Transactional outbox pattern
    VendorEventOutboxDispatcher  → Vendor-specific outbox with idempotency
    DocumentEventOutboxDispatcher → Document-specific outbox for lifecycle events
    AsyncEventDispatcher         → FastAPI async event dispatch
"""

from infrastructure.events.async_dispatcher import AsyncEventDispatcher
from infrastructure.events.dispatcher import EventDispatcher
from infrastructure.events.document_outbox import DocumentEventOutboxDispatcher
from infrastructure.events.outbox import EventOutboxDispatcher
from infrastructure.events.vendor_outbox import VendorEventOutboxDispatcher

__all__ = [
    "AsyncEventDispatcher",
    "DocumentEventOutboxDispatcher",
    "EventDispatcher",
    "EventOutboxDispatcher",
    "VendorEventOutboxDispatcher",
]
