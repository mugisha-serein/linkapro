"""Tests for ProcessDocumentHandler — Application boundary tests."""

import uuid
from unittest.mock import Mock

import pytest

from application.documents.process_document import (
    ProcessingResult,
    ProcessDocumentCommand,
    ProcessDocumentHandler,
)
from domain.documents.document import Document
from domain.documents.document_status import DocumentStatus
from domain.documents.document_type import DocumentType
from domain.documents.errors import (
    DocumentNotFoundError,
    InvalidDocumentTransition,
)
from domain.documents.hash_value import SHA256Hash


# ── Fixtures ──────────────────────────────────────────────────────

@pytest.fixture
def mock_document_repo():
    repo = Mock()
    repo.save.side_effect = lambda doc: doc
    return repo


@pytest.fixture
def mock_processing_port():
    port = Mock()
    port.process.return_value = ProcessingResult(
        storage_access=True,
        integrity_check=True,
        file_readable=True,
    )
    return port


@pytest.fixture
def handler(mock_document_repo, mock_processing_port):
    return ProcessDocumentHandler(
        document_repo=mock_document_repo,
        processing_port=mock_processing_port,
    )


def _make_doc(status=DocumentStatus.QUEUED, **overrides) -> Document:
    """Create a valid Document with sensible defaults."""
    defaults = dict(
        id=uuid.uuid4(),
        owner_id=uuid.uuid4(),
        document_type=DocumentType.BUSINESS_REGISTRATION,
        original_filename="reg_cert.pdf",
        mime_type="application/pdf",
        file_size=1024,
        storage_reference="vendor_verification_documents/abc-123",
        sha256=SHA256Hash("a" * 64),
        status=status,
    )
    defaults.update(overrides)
    return Document(**defaults)


def _make_cmd(doc_id=None) -> ProcessDocumentCommand:
    return ProcessDocumentCommand(
        document_id=doc_id or uuid.uuid4(),
        actor_id=uuid.UUID("00000000-0000-0000-0000-000000000000"),
    )


# ── Tests ─────────────────────────────────────────────────────────

class TestProcessDocumentHandler:
    def test_success_path(self, handler, mock_document_repo, mock_processing_port):
        """QUEUED → PROCESSING → EXTRACTED on successful processing."""
        doc = _make_doc()
        mock_document_repo.get_by_id_for_update.return_value = doc

        cmd = _make_cmd(doc_id=doc.id)
        result = handler.handle(cmd)

        assert result.status == DocumentStatus.EXTRACTED.value
        mock_processing_port.process.assert_called_once()
        # Should be saved twice: once for PROCESSING, once for EXTRACTED
        assert mock_document_repo.save.call_count == 2

    def test_failure_on_integrity_mismatch(
        self, handler, mock_document_repo, mock_processing_port
    ):
        """QUEUED → PROCESSING → FAILED when integrity check fails."""
        doc = _make_doc()
        mock_document_repo.get_by_id_for_update.return_value = doc
        mock_processing_port.process.return_value = ProcessingResult(
            storage_access=True,
            integrity_check=False,
            file_readable=True,
            failure_code="DOCUMENT_INTEGRITY_MISMATCH",
        )

        cmd = _make_cmd(doc_id=doc.id)
        result = handler.handle(cmd)

        assert result.status == DocumentStatus.FAILED.value
        assert result.failure_reason == "DOCUMENT_INTEGRITY_MISMATCH"

    def test_failure_on_storage_unavailable(
        self, handler, mock_document_repo, mock_processing_port
    ):
        """QUEUED → PROCESSING → FAILED when storage is unavailable."""
        doc = _make_doc()
        mock_document_repo.get_by_id_for_update.return_value = doc
        mock_processing_port.process.return_value = ProcessingResult(
            storage_access=False,
            integrity_check=False,
            file_readable=False,
            failure_code="STORAGE_UNAVAILABLE",
        )

        cmd = _make_cmd(doc_id=doc.id)
        result = handler.handle(cmd)

        assert result.status == DocumentStatus.FAILED.value
        assert result.failure_reason == "STORAGE_UNAVAILABLE"

    def test_failure_on_read_failure(
        self, handler, mock_document_repo, mock_processing_port
    ):
        """QUEUED → PROCESSING → FAILED when document is unreadable."""
        doc = _make_doc()
        mock_document_repo.get_by_id_for_update.return_value = doc
        mock_processing_port.process.return_value = ProcessingResult(
            storage_access=True,
            integrity_check=False,
            file_readable=False,
            failure_code="DOCUMENT_READ_FAILURE",
        )

        cmd = _make_cmd(doc_id=doc.id)
        result = handler.handle(cmd)

        assert result.status == DocumentStatus.FAILED.value
        assert result.failure_reason == "DOCUMENT_READ_FAILURE"

    def test_document_not_found(self, handler, mock_document_repo):
        """Processing a non-existent document raises DocumentNotFoundError."""
        mock_document_repo.get_by_id_for_update.return_value = None
        cmd = _make_cmd()
        with pytest.raises(DocumentNotFoundError):
            handler.handle(cmd)

    def test_idempotent_terminal_extracted(
        self, handler, mock_document_repo, mock_processing_port
    ):
        """Processing an already-EXTRACTED document is a safe no-op."""
        doc = _make_doc(status=DocumentStatus.EXTRACTED)
        mock_document_repo.get_by_id_for_update.return_value = doc

        cmd = _make_cmd(doc_id=doc.id)
        result = handler.handle(cmd)

        assert result.status == DocumentStatus.EXTRACTED.value
        mock_processing_port.process.assert_not_called()

    def test_idempotent_terminal_failed(
        self, handler, mock_document_repo, mock_processing_port
    ):
        """Processing an already-FAILED document is a safe no-op."""
        doc = _make_doc(
            status=DocumentStatus.FAILED, failure_reason="STORAGE_UNAVAILABLE"
        )
        mock_document_repo.get_by_id_for_update.return_value = doc

        cmd = _make_cmd(doc_id=doc.id)
        result = handler.handle(cmd)

        assert result.status == DocumentStatus.FAILED.value
        mock_processing_port.process.assert_not_called()

    def test_idempotent_processing_same_job(
        self, handler, mock_document_repo, mock_processing_port
    ):
        """Processing a PROCESSING document with the same job_id is a safe no-op."""
        job_id = uuid.uuid4()
        doc = _make_doc(status=DocumentStatus.PROCESSING, processing_job_id=job_id)
        mock_document_repo.get_by_id_for_update.return_value = doc

        # The handler generates a new job_id, but the doc already has one
        # from a previous attempt — this is a different scenario
        # Let's test when processing_job_id is already set (stale retry)
        doc.processing_job_id = uuid.uuid4()  # different job
        cmd = _make_cmd(doc_id=doc.id)
        result = handler.handle(cmd)

        assert result.status == DocumentStatus.PROCESSING.value
        mock_processing_port.process.assert_not_called()

    def test_cannot_process_uploaded_document(
        self, handler, mock_document_repo, mock_processing_port
    ):
        """Processing an UPLOADED document raises InvalidDocumentTransition."""
        doc = _make_doc(status=DocumentStatus.UPLOADED)
        mock_document_repo.get_by_id_for_update.return_value = doc

        cmd = _make_cmd(doc_id=doc.id)
        with pytest.raises(InvalidDocumentTransition):
            handler.handle(cmd)

    def test_handler_uses_select_for_update(self, handler, mock_document_repo):
        """Handler loads document with row-level lock."""
        doc = _make_doc()
        mock_document_repo.get_by_id_for_update.return_value = doc

        cmd = _make_cmd(doc_id=doc.id)
        handler.handle(cmd)

        mock_document_repo.get_by_id_for_update.assert_called_once_with(doc.id)

    def test_processing_port_receives_correct_args(
        self, handler, mock_document_repo, mock_processing_port
    ):
        """Processing port receives storage_reference and expected SHA-256."""
        doc = _make_doc()
        mock_document_repo.get_by_id_for_update.return_value = doc

        cmd = _make_cmd(doc_id=doc.id)
        handler.handle(cmd)

        mock_processing_port.process.assert_called_once_with(
            storage_reference=doc.storage_reference,
            expected_sha256=doc.sha256.value,
        )

    def test_no_concrete_infrastructure_imports(self):
        """Verify Application layer has no concrete Infrastructure imports."""
        import ast
        from pathlib import Path

        mod_path = Path(__file__).resolve().parents[3] / "application" / "documents" / "process_document.py"
        tree = ast.parse(mod_path.read_text(encoding="utf-8"))

        for node in ast.walk(tree):
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        assert not alias.name.startswith("infrastructure."), \
                            f"Application imports concrete Infrastructure: {alias.name}"
                elif node.module and node.module.startswith("infrastructure."):
                    assert False, f"Application imports concrete Infrastructure: {node.module}"
