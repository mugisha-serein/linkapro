"""Tests for OCR Celery task."""

import uuid
from unittest.mock import Mock, patch

import pytest

from application.documents.run_document_ocr import RunDocumentOCRCommand


# ── Tests ─────────────────────────────────────────────────────────

class TestRunDocumentOCRTask:
    def test_task_accepts_identifiers_only(self):
        """Task accepts document_id, processing_run_id, language."""
        from tasks.ocr_tasks import run_document_ocr_task

        import inspect
        sig = inspect.signature(run_document_ocr_task.run)
        params = list(sig.parameters.keys())
        assert "document_id" in params
        assert "processing_run_id" in params
        assert "language" in params

    def test_task_does_not_receive_bytes(self):
        """Task never receives file bytes — only identifiers."""
        from tasks.ocr_tasks import run_document_ocr_task

        import inspect
        sig = inspect.signature(run_document_ocr_task.run)
        params = list(sig.parameters.keys())
        # Should not have any bytes/IO parameters
        assert "file_bytes" not in params
        assert "pdf_bytes" not in params

    def test_task_invokes_application_handler(self):
        """Task delegates to RunDocumentOCRHandler."""
        from tasks.ocr_tasks import run_document_ocr_task

        doc_id = str(uuid.uuid4())
        run_id = str(uuid.uuid4())
        mock_dto = Mock()
        mock_dto.status = "extracted"

        with patch(
            "interface.documents.document_services.get_run_document_ocr_handler"
        ) as mock_get_handler:
            mock_handler = Mock()
            mock_handler.handle.return_value = mock_dto
            mock_get_handler.return_value = mock_handler

            result = run_document_ocr_task.run(doc_id, run_id)

            mock_handler.handle.assert_called_once()
            call_args = mock_handler.handle.call_args[0][0]
            assert isinstance(call_args, RunDocumentOCRCommand)
            assert str(call_args.document_id) == doc_id
            assert str(call_args.processing_run_id) == run_id

    def test_task_returns_status_dict(self):
        """Task returns a dict with status and identifiers."""
        from tasks.ocr_tasks import run_document_ocr_task

        doc_id = str(uuid.uuid4())
        run_id = str(uuid.uuid4())
        mock_dto = Mock()
        mock_dto.status = "extracted"

        with patch(
            "interface.documents.document_services.get_run_document_ocr_handler"
        ) as mock_get_handler:
            mock_handler = Mock()
            mock_handler.handle.return_value = mock_dto
            mock_get_handler.return_value = mock_handler

            result = run_document_ocr_task.run(doc_id, run_id)

            assert result["status"] == "extracted"
            assert result["document_id"] == doc_id
            assert result["processing_run_id"] == run_id

    def test_task_handles_processing_exception(self):
        """Task handles processing exceptions gracefully."""
        from tasks.ocr_tasks import run_document_ocr_task

        doc_id = str(uuid.uuid4())
        run_id = str(uuid.uuid4())

        with patch(
            "interface.documents.document_services.get_run_document_ocr_handler"
        ) as mock_get_handler:
            mock_handler = Mock()
            mock_handler.handle.side_effect = RuntimeError("OCR error")
            mock_get_handler.return_value = mock_handler

            result = run_document_ocr_task.run(doc_id, run_id)

            assert result["status"] == "failed"
            assert result["failure_code"] == "OCR_ENGINE_ERROR"

    def test_task_does_not_directly_mutate_orm_state(self):
        """Task does not directly mutate ORM state."""
        import ast
        from pathlib import Path

        mod_path = Path(__file__).resolve().parents[2] / "tasks" / "ocr_tasks.py"
        source = mod_path.read_text(encoding="utf-8")

        forbidden_patterns = [
            "CanonicalDocument.objects.create(",
            "CanonicalDocument.objects.update(",
            "ProcessingRun.objects.create(",
            "OCREvidence.objects.create(",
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

    def test_task_is_idempotent(self):
        """Running the same task twice produces the same result."""
        from tasks.ocr_tasks import run_document_ocr_task

        doc_id = str(uuid.uuid4())
        run_id = str(uuid.uuid4())
        mock_dto = Mock()
        mock_dto.status = "extracted"

        with patch(
            "interface.documents.document_services.get_run_document_ocr_handler"
        ) as mock_get_handler:
            mock_handler = Mock()
            mock_handler.handle.return_value = mock_dto
            mock_get_handler.return_value = mock_handler

            result1 = run_document_ocr_task.run(doc_id, run_id)
            result2 = run_document_ocr_task.run(doc_id, run_id)

            assert result1 == result2
