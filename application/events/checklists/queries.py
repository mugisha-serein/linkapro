import uuid
from dataclasses import dataclass


@dataclass(frozen=True)
class GetChecklistQuery:
    checklist_id: uuid.UUID


@dataclass(frozen=True)
class ListChecklistsByEventQuery:
    event_id: uuid.UUID
