"""Question answer repository — Django ORM implementation."""

import uuid

from django.core.exceptions import ObjectDoesNotExist

from domain.events.workspace.entity import EventQuestionAnswer
from domain.events.workspace.interfaces import (
    QuestionAnswerRepository as IQuestionAnswerRepository,
)
from infrastructure.events.models import EventQuestionAnswer as DjangoQA


class QuestionAnswerRepository(IQuestionAnswerRepository):
    def get_by_id(self, qa_id: uuid.UUID) -> EventQuestionAnswer | None:
        try:
            obj = DjangoQA.objects.get(id=qa_id)
            return self._to_domain(obj)
        except ObjectDoesNotExist:
            return None

    def list_by_stage(self, stage_id: uuid.UUID) -> list[EventQuestionAnswer]:
        objs = DjangoQA.objects.filter(stage_id=stage_id).order_by("question")
        return [self._to_domain(obj) for obj in objs]

    def list_by_event(self, event_id: uuid.UUID) -> list[EventQuestionAnswer]:
        objs = DjangoQA.objects.filter(event_id=event_id).order_by(
            "stage__order", "question"
        )
        return [self._to_domain(obj) for obj in objs]

    def save(self, qa: EventQuestionAnswer) -> EventQuestionAnswer:
        try:
            obj = DjangoQA.objects.get(id=qa.id)
        except DjangoQA.DoesNotExist:
            obj = DjangoQA(id=qa.id)

        obj.event_id = qa.event_id
        obj.stage_id = qa.stage_id
        obj.question = qa.question
        obj.answer = qa.answer
        obj.version = qa.version
        obj.save()
        return self._to_domain(obj)

    def delete(self, qa_id: uuid.UUID) -> None:
        DjangoQA.objects.filter(id=qa_id).delete()

    def _to_domain(self, model: DjangoQA) -> EventQuestionAnswer:
        return EventQuestionAnswer(
            id=model.id,
            event_id=model.event_id,
            stage_id=model.stage_id,
            question=model.question,
            answer=model.answer,
            version=model.version,
            created_at=model.created_at,
            updated_at=model.updated_at,
        )
