"""Document repository — Django ORM implementation."""

import uuid

from django.core.exceptions import ObjectDoesNotExist

from domain.events.workspace.entity import EventDocument
from domain.events.workspace.interfaces import DocumentRepository as IDocumentRepository
from infrastructure.events.models import EventDocument as DjangoDocument


class DocumentRepository(IDocumentRepository):
    def get_by_id(self, doc_id: uuid.UUID) -> EventDocument | None:
        try:
            obj = DjangoDocument.objects.get(id=doc_id)
            return self._to_domain(obj)
        except ObjectDoesNotExist:
            return None

    def list_by_event(self, event_id: uuid.UUID) -> list[EventDocument]:
        objs = DjangoDocument.objects.filter(event_id=event_id).order_by("-created_at")
        return [self._to_domain(obj) for obj in objs]

    def save(self, doc: EventDocument) -> EventDocument:
        try:
            obj = DjangoDocument.objects.get(id=doc.id)
        except DjangoDocument.DoesNotExist:
            obj = DjangoDocument(id=doc.id)

        obj.event_id = doc.event_id
        obj.stage_id = doc.stage_id
        obj.title = doc.title
        obj.document_type = doc.document_type
        obj.file_url = doc.file_url
        obj.notes = doc.notes
        obj.version = doc.version
        obj.save()
        return self._to_domain(obj)

    def delete(self, doc_id: uuid.UUID) -> None:
        DjangoDocument.objects.filter(id=doc_id).delete()

    def _to_domain(self, model: DjangoDocument) -> EventDocument:
        return EventDocument(
            id=model.id,
            event_id=model.event_id,
            stage_id=model.stage_id,
            title=model.title,
            document_type=model.document_type,
            file_url=model.file_url,
            notes=model.notes,
            version=model.version,
            created_at=model.created_at,
            updated_at=model.updated_at,
        )
