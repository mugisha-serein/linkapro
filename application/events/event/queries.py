import uuid
from dataclasses import dataclass


@dataclass(frozen=True)
class GetEventQuery:
    event_id: uuid.UUID
    actor_id: uuid.UUID


@dataclass(frozen=True)
class ListMyEventsQuery:
    """List events owned by the authenticated actor.

    The application derives planner scope from the actor_id.
    No caller-supplied planner_id is trusted.
    """

    actor_id: uuid.UUID
