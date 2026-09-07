"""Tests for canonical document processing Celery task."""

import uuid
from unittest.mock import Mock, patch

import pytest

from application.documents.process_document import (
    ProcessingResult,
    ProcessDocumentCommand,
)
from domain.documents.document_status import DocumentStatus


# ── Tests ─────────────────────────────────────────────────────────

class TestProcessDocumentTask:
    def test_task_accepts_document_id_string(self):
        """Task accepts document_id as a string."""
        from tasks.canonical_document_tasks import process_document_task

        # Verify the task signature accepts a string
        import inspect
        sig = inspect.signature(process_document_task.run)
        params = list(sig.parameters.keys())
        assert "document_id" in params

    def test_task_does_not_receive_file_bytes(self):
        """Task never receives file bytes — only document_id string."""
        from tasks.canonical_document_tasks import process_document_task

        import inspect
        sig = inspect.signature(process_document_task.run)
        params = list(sig.parameters.keys())
        # Should only have document_id (and self from bind=True)
        assert params == ["document_id"]

    def test_task_invokes_application_handler(self):
        """Task delegates to ProcessDocumentHandler, not direct ORM."""
        from tasks.canonical_document_tasks import process_document_task

        doc_id = str(uuid.uuid4())
        mock_dto = Mock()
        mock_dto.status = "extracted"

        with patch(
            "interface.documents.document_services.get_process_document_handler"
        ) as mock_get_handler:
            mock_handler = Mock()
            mock_handler.handle.return_value = mock_dto
            mock_get_handler.return_value = mock_handler

            result = process_document_task.run(doc_id)

            mock_handler.handle.assert_called_once()
            call_args = mock_handler.handle.call_args[0][0]
            assert isinstance(call_args, ProcessDocumentCommand)
            assert str(call_args.document_id) == doc_id

    def test_task_does_not_directly_mutate_orm_state(self):
        """Task does not directly mutate CanonicalDocument ORM state."""
        import ast
        from pathlib import Path

        mod_path = Path(__file__).resolve().parents[2] / "tasks" / "canonical_document_tasks.py"
        source = mod_path.read_text(encoding="utf-8")

        forbidden_patterns = [
            "CanonicalDocument.objects.create(",
            "CanonicalDocument.objects.update(",
            ".status =",
            ".save(",
        ]

        violations = []
        for line_no, line in enumerate(source.splitlines(), start=1):
            stripped = line.strip()
            if stripped.startswith("#"):
                continue
            for pattern in forbidden_patterns:
                if pattern in stripped:
                    violations.append(f"Line {line_no}: {stripped}")

        assert violations == [], (
            "Task directly mutates ORM state:\n"
            + "\n".join(f"  - {v}" for v in violations)
        )

    def test_task_returns_status_dict(self):
        """Task returns a dict with status and document_id."""
        from tasks.canonical_document_tasks import process_document_task

        doc_id = str(uuid.uuid4())
        mock_dto = Mock()
        mock_dto.status = "extracted"

        with patch(
            "interface.documents.document_services.get_process_document_handler"
        ) as mock_get_handler:
            mock_handler = Mock()
            mock_handler.handle.return_value = mock_dto
            mock_get_handler.return_value = mock_handler

            result = process_document_task.run(doc_id)

            assert result["status"] == "extracted"
            assert result["document_id"] == doc_id

    def test_task_handles_processing_exception(self):
        """Task handles processing exceptions gracefully."""
        from tasks.canonical_document_tasks import process_document_task

        doc_id = str(uuid.uuid4())

        with patch(
            "interface.documents.document_services.get_process_document_handler"
        ) as mock_get_handler:
            mock_handler = Mock()
            mock_handler.handle.side_effect = RuntimeError("processing error")
            mock_get_handler.return_value = mock_handler

            result = process_document_task.run(doc_id)

            assert result["status"] == "failed"
            assert result["document_id"] == doc_id
            assert result["failure_code"] == "PROCESSING_EXCEPTION"

    def test_task_is_idempotent(self):
        """Running the same task twice produces the same result."""
        from tasks.canonical_document_tasks import process_document_task

        doc_id = str(uuid.uuid4())
        mock_dto = Mock()
        mock_dto.status = "extracted"

        with patch(
            "interface.documents.document_services.get_process_document_handler"
        ) as mock_get_handler:
            mock_handler = Mock()
            mock_handler.handle.return_value = mock_dto
            mock_get_handler.return_value = mock_handler

            result1 = process_document_task.run(doc_id)
            result2 = process_document_task.run(doc_id)

            assert result1 == result2

    def test_task_does_not_retry_permanent_failure(self):
        """Task does not retry when the handler returns a permanent failure."""
        from tasks.canonical_document_tasks import process_document_task

        doc_id = str(uuid.uuid4())
        mock_dto = Mock()
        mock_dto.status = "failed"
        mock_dto.failure_reason = "DOCUMENT_INTEGRITY_MISMATCH"

        with patch(
            "interface.documents.document_services.get_process_document_handler"
        ) as mock_get_handler:
            mock_handler = Mock()
            mock_handler.handle.return_value = mock_dto
            mock_get_handler.return_value = mock_handler

            result = process_document_task.run(doc_id)
            assert result["status"] == "failed"
            # Handler succeeded (returned a DTO) — no retry needed
            assert mock_handler.handle.call_count == 1
