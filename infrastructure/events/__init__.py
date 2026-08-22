"""Infrastructure event dispatching and outbox implementations.

Dispatchers:
    AsyncEventDispatcher         → FastAPI async event dispatch
    EventDispatcher              → Django signal-based event dispatch
    EventOutboxDispatcher        → Transactional outbox pattern
    VendorEventOutboxDispatcher  → Vendor-specific outbox with idempotency
    DocumentEventOutboxDispatcher → Document-specific outbox for lifecycle events

Note: Django-dependent modules are lazy-imported to avoid crashes when
FastAPI (without Django) imports this package.
"""

from __future__ import annotations

import importlib
from typing import TYPE_CHECKING

if TYPE_CHECKING:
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

# Lazy module proxy so that Django-dependent dispatchers are only
# imported when actually accessed (not at package import time).
_LAZY_IMPORTS: dict[str, tuple[str, str]] = {
    "AsyncEventDispatcher": (
        "infrastructure.events.async_dispatcher",
        "AsyncEventDispatcher",
    ),
    "EventDispatcher": ("infrastructure.events.dispatcher", "EventDispatcher"),
    "EventOutboxDispatcher": ("infrastructure.events.outbox", "EventOutboxDispatcher"),
    "VendorEventOutboxDispatcher": (
        "infrastructure.events.vendor_outbox",
        "VendorEventOutboxDispatcher",
    ),
    "DocumentEventOutboxDispatcher": (
        "infrastructure.events.document_outbox",
        "DocumentEventOutboxDispatcher",
    ),
}


def __getattr__(name: str):
    if name in _LAZY_IMPORTS:
        module_path, attr_name = _LAZY_IMPORTS[name]
        module = importlib.import_module(module_path)
        return getattr(module, attr_name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
