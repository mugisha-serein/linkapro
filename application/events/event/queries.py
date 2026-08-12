import uuid
from dataclasses import dataclass


@dataclass(frozen=True)
class GetEventQuery:
    event_id: uuid.UUID


@dataclass(frozen=True)
class ListEventsByPlannerQuery:
    planner_id: uuid.UUID
