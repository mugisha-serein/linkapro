"""Serializers for the new Document aggregate.

These serializers handle the upload request and document status responses.
They do NOT perform business validation — that belongs to the Application layer.
"""

from rest_framework import serializers


class CreateDocumentSerializer(serializers.Serializer):
    """Validate the document upload request payload."""

    document_type = serializers.ChoiceField(
        choices=[
            "business_registration",
            "tax_certificate",
            "trade_license",
            "owner_id",
            "other",
        ],
        help_text="Type of verification document",
    )
    document = serializers.FileField(
        help_text="The document file (PDF only for now)",
    )


class DocumentResponseSerializer(serializers.Serializer):
    """Serialize a Document DTO for full API responses (admin/internal)."""

    id = serializers.UUIDField(read_only=True)
    owner_id = serializers.UUIDField(read_only=True)
    document_type = serializers.CharField(read_only=True)
    original_filename = serializers.CharField(read_only=True)
    mime_type = serializers.CharField(read_only=True)
    file_size = serializers.IntegerField(read_only=True)
    storage_reference = serializers.CharField(read_only=True)
    sha256 = serializers.CharField(read_only=True)
    status = serializers.CharField(read_only=True)
    failure_reason = serializers.CharField(read_only=True, allow_null=True)
    created_at = serializers.DateTimeField(read_only=True)
    updated_at = serializers.DateTimeField(read_only=True)


class DocumentStatusResponseSerializer(serializers.Serializer):
    """Serialize a Document DTO for public status responses.

    SECURITY: This serializer does NOT include:
    - storage_reference (opaque internal reference)
    - owner_id (not needed for status check)
    - mime_type / file_size (not needed for status)

    It only exposes status-critical fields.
    """

    id = serializers.UUIDField(read_only=True)
    document_type = serializers.CharField(read_only=True)
    status = serializers.CharField(read_only=True)
    failure_reason = serializers.CharField(read_only=True, allow_null=True)
    created_at = serializers.DateTimeField(read_only=True)
    updated_at = serializers.DateTimeField(read_only=True)
