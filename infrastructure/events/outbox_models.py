"""Outbox model adapter — centralizes the infrastructure→interface dependency.

The EventDomainEventOutbox Django model currently lives in the interface layer
(interface.events.models.audit) because Django requires models to be in apps
that are registered in INSTALLED_APPS.  Infrastructure repositories and
dispatchers need this model for persistence operations.

This module provides a SINGLE centralized import point for all outbox models.
All infrastructure code that needs outbox models MUST import from here,
not directly from interface.events.models.

When the model is eventually moved to its own infrastructure app,
only this file needs to change.
"""

from infrastructure.events.models import EventDomainEventOutbox

__all__ = ["EventDomainEventOutbox"]
