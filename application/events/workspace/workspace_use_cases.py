"""Application use cases for workspace generation, upgrade, and migration.

These handlers coordinate the workspace generation flow through the
WorkspaceGenerationPort, keeping the Application layer free of
Infrastructure and Interface dependencies.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any

from application.events.shared.authorization import (
    AuthorizationError,
    require_owner,
)
from application.events.shared.ports import WorkspaceGenerationPort
from domain.events.event.errors import EventNotFound
from domain.events.event.interfaces import IEventRepository


class GenerateWorkspaceHandler:
    """Generate workspace for an event through the port.

    This is the Application-level use case that coordinates:
    1. Authorization (owner only)
    2. Port invocation (Infrastructure does the actual generation)
    """

    def __init__(
        self,
        workspace_port: WorkspaceGenerationPort,
        event_repo: IEventRepository,
    ) -> None:
        self._workspace_port = workspace_port
        self._event_repo = event_repo

    def generate(self, event_id: uuid.UUID, actor_id: uuid.UUID) -> None:
        """Generate workspace records for *event_id*.

        Authorization: only the event owner may trigger generation.
        """
        event = self._event_repo.get_by_id(event_id)
        if not event:
            raise EventNotFound("Event not found")
        require_owner(event_planner_id=event.planner_id, actor_id=actor_id)
        self._workspace_port.generate_for_event(event_id)


class CheckWorkspaceUpgradeHandler:
    """Check whether a workspace template upgrade is available.

    This is a read-only use case that returns upgrade status
    without performing any mutations.
    """

    def __init__(
        self,
        workspace_port: WorkspaceGenerationPort,
        event_repo: IEventRepository,
    ) -> None:
        self._workspace_port = workspace_port
        self._event_repo = event_repo

    def check(self, event_id: uuid.UUID, actor_id: uuid.UUID) -> dict:
        """Check upgrade availability for *event_id*.

        Authorization: only the event owner may check upgrades.
        """
        event = self._event_repo.get_by_id(event_id)
        if not event:
            raise EventNotFound("Event not found")
        require_owner(event_planner_id=event.planner_id, actor_id=actor_id)
        return self._workspace_port.check_upgrade(event_id)


class MigrateWorkspaceHandler:
    """Migrate an event workspace to the latest template version.

    This is a write use case that coordinates:
    1. Authorization (owner only)
    2. Port invocation (Infrastructure does the actual migration)
    """

    def __init__(
        self,
        workspace_port: WorkspaceGenerationPort,
        event_repo: IEventRepository,
    ) -> None:
        self._workspace_port = workspace_port
        self._event_repo = event_repo

    def migrate(self, event_id: uuid.UUID, actor_id: uuid.UUID) -> dict:
        """Migrate workspace to latest template version.

        Authorization: only the event owner may migrate.
        """
        event = self._event_repo.get_by_id(event_id)
        if not event:
            raise EventNotFound("Event not found")
        require_owner(event_planner_id=event.planner_id, actor_id=actor_id)
        return self._workspace_port.migrate_to_latest(event_id)
