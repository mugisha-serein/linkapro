"""Views for the new Document aggregate.

These views handle document upload and status queries for the
new canonical Document model.  They delegate ALL business logic
to Application handlers.
"""

from __future__ import annotations

import logging
import uuid

from django.db import transaction
from rest_framework import status
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from interface.vendors.models import VendorProfile

from .document_serializers import CreateDocumentSerializer
from .document_services import get_create_document_handler

logger = logging.getLogger(__name__)


class DocumentUploadView(APIView):
    """Upload a new verification document.

    POST /api/django/documents/upload/

    The document is:
    1. Validated (PDF only for now)
    2. Hashed (SHA-256)
    3. Stored (Cloudinary)
    4. Registered in the canonical Document model
    5. Processing scheduled via Celery on_commit
    """

    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser]

    def post(self, request):
        serializer = CreateDocumentSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        uploaded_file = request.FILES.get("document")
        if not uploaded_file:
            return Response(
                {"detail": "No document file provided."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Find the vendor profile for the current user
        vendor_profile = VendorProfile.objects.filter(
            user=request.user
        ).first()
        if not vendor_profile:
            return Response(
                {"detail": "No vendor profile found."},
                status=status.HTTP_404_NOT_FOUND,
            )

        # Basic file validation (PDF only)
        content_type = getattr(uploaded_file, "content_type", "") or ""
        filename = uploaded_file.name or ""
        if content_type != "application/pdf" or not filename.lower().endswith(".pdf"):
            return Response(
                {"detail": "Only PDF files are accepted for verification documents."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        from application.documents.create_document import CreateDocumentCommand

        cmd = CreateDocumentCommand(
            actor_id=request.user.id,
            owner_id=vendor_profile.id,
            document_type=serializer.validated_data["document_type"],
            original_filename=filename,
            mime_type=content_type,
            file_size=uploaded_file.size,
            file_obj=uploaded_file,
        )

        handler = get_create_document_handler()
        try:
            doc_dto = handler.handle(cmd)
        except Exception as exc:
            return Response(
                {"detail": str(exc)},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Schedule processing via Celery AFTER the transaction commits.
        # This ensures the worker never receives a document ID whose
        # creation transaction later rolls back.
        document_id = str(doc_dto.id)
        transaction.on_commit(
            lambda: _schedule_document_processing(document_id)
        )

        return Response(
            {
                "id": str(doc_dto.id),
                "document_type": doc_dto.document_type,
                "status": doc_dto.status,
                "sha256": doc_dto.sha256,
                "message": "Document uploaded successfully.",
            },
            status=status.HTTP_201_CREATED,
        )


def _schedule_document_processing(document_id: str) -> None:
    """Schedule the processing task via Celery.

    Called from transaction.on_commit — must never fail silently.
    """
    try:
        from tasks.canonical_document_tasks import process_document_task

        process_document_task.delay(document_id)
    except Exception:
        logger.exception(
            "Failed to schedule document processing task.",
            extra={"document_id": document_id},
        )


class DocumentStatusView(APIView):
    """Check the status of a document.

    GET /api/django/documents/<uuid:document_id>/

    Authorization: the requesting user must own the vendor profile
    that owns the document.

    SECURITY: This endpoint does NOT expose:
    - storage_reference (opaque internal reference)
    - Cloudinary URLs or raw URLs
    - internal storage keys
    - sensitive metadata
    """

    permission_classes = [IsAuthenticated]

    def get(self, request, document_id):
        try:
            doc_id = uuid.UUID(str(document_id))
        except ValueError:
            return Response(
                {"detail": "Invalid document ID."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        from infrastructure.documents.repository import DjangoDocumentRepository

        repo = DjangoDocumentRepository()
        document = repo.get_by_id(doc_id)
        if document is None:
            return Response(
                {"detail": "Document not found."},
                status=status.HTTP_404_NOT_FOUND,
            )

        # Authorization: verify the user owns the vendor profile
        vendor_profile = VendorProfile.objects.filter(
            user=request.user, id=document.owner_id
        ).first()
        if not vendor_profile:
            return Response(
                {"detail": "Not authorized to view this document."},
                status=status.HTTP_403_FORBIDDEN,
            )

        from application.documents.dtos import DocumentDTO
        from .document_serializers import DocumentStatusResponseSerializer

        doc_dto = DocumentDTO.from_domain(document)
        return Response(DocumentStatusResponseSerializer(doc_dto).data)
