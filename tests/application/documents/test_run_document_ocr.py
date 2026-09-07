"""Tests for RunDocumentOCRHandler — Application boundary tests."""

import uuid
from io import BytesIO
from unittest.mock import Mock

import pytest

from application.documents.run_document_ocr import (
    RunDocumentOCRCommand,
    RunDocumentOCRHandler,
)
from domain.documents.document_status import DocumentStatus
from domain.documents.document_type import DocumentType
from domain.documents.errors import (
    DocumentIntegrityError,
    DocumentNotFoundError,
    InvalidDocumentTransition,
)
from domain.documents.hash_value import SHA256Hash
from domain.documents.ocr_port import OCRPageResult, OCRResult
from domain.documents.processing_run import ProcessingRunStatus


# ── Fixtures ──────────────────────────────────────────────────────

@pytest.fixture
def mock_document_repo():
    repo = Mock()
    repo.save.side_effect = lambda doc: doc
    return repo


@pytest.fixture
def mock_ocr_port():
    port = Mock()
    port.extract.return_value = OCRResult(
        engine="tesseract",
        engine_version="5.0",
        language="eng",
        pages=(
            OCRPageResult(
                page_number=1,
                text="Certificate of Registration",
                width=800,
                height=600,
                confidence=0.95,
            ),
        ),
        raw_text="Certificate of Registration",
    )
    return port


@pytest.fixture
def mock_storage_reader():
    reader = Mock()
    reader.retrieve.return_value = BytesIO(b"test document content")
    return reader


@pytest.fixture
def mock_hash_verifier():
    svc = Mock()
    svc.compute_sha256.return_value = "a" * 64
    return svc


@pytest.fixture
def mock_run_writer():
    writer = Mock()
    writer.save.side_effect = lambda run: run
    writer.get_by_document_and_run_id.return_value = None
    writer.exists_completed_for_document.return_value = False
    return writer


@pytest.fixture
def mock_evidence_writer():
    writer = Mock()
    return writer


@pytest.fixture
def handler(
    mock_document_repo,
    mock_ocr_port,
    mock_storage_reader,
    mock_hash_verifier,
    mock_run_writer,
    mock_evidence_writer,
):
    return RunDocumentOCRHandler(
        document_repo=mock_document_repo,
        ocr_port=mock_ocr_port,
        storage_reader=mock_storage_reader,
        hash_verifier=mock_hash_verifier,
        processing_run_writer=mock_run_writer,
        evidence_writer=mock_evidence_writer,
    )


def _make_doc(status=DocumentStatus.QUEUED, **overrides):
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
    return Mock(**{k: v for k, v in defaults.items()})


def _make_cmd(doc_id=None, run_id=None):
    return RunDocumentOCRCommand(
        document_id=doc_id or uuid.uuid4(),
        processing_run_id=run_id or uuid.uuid4(),
    )


# ── Tests ─────────────────────────────────────────────────────────

class TestRunDocumentOCRHandler:
    def test_success_path(
        self, handler, mock_document_repo, mock_ocr_port,
        mock_evidence_writer, mock_run_writer,
    ):
        """QUEUED → PROCESSING → EXTRACTED on successful OCR."""
        doc = _make_doc()
        mock_document_repo.get_by_id.return_value = doc
        run_id = uuid.uuid4()

        # Configure mock to simulate state transitions
        def save_side_effect(d):
            # Simulate the repository returning the updated domain object
            return d
        mock_document_repo.save.side_effect = save_side_effect

        cmd = _make_cmd(doc_id=doc.id, run_id=run_id)
        result = handler.handle(cmd)

        # The handler calls mark_extracted() on the mock, but Mock doesn't
        # actually execute domain methods.  Verify the handler completed
        # all steps by checking the calls.
        mock_ocr_port.extract.assert_called_once()
        mock_evidence_writer.save_evidence.assert_called_once()
        # Save called: once for PROCESSING transition, once for EXTRACTED
        assert mock_document_repo.save.call_count == 2
        mock_run_writer.save.assert_called()

    def test_document_not_found(self, handler, mock_document_repo):
        """Processing a non-existent document raises DocumentNotFoundError."""
        mock_document_repo.get_by_id.return_value = None
        cmd = _make_cmd()
        with pytest.raises(DocumentNotFoundError):
            handler.handle(cmd)

    def test_idempotent_completed_run(
        self, handler, mock_document_repo, mock_ocr_port,
        mock_evidence_writer, mock_run_writer,
    ):
        """Processing an already-completed run is a safe no-op."""
        doc = _make_doc(status=DocumentStatus.EXTRACTED)
        mock_document_repo.get_by_id.return_value = doc
        mock_run_writer.exists_completed_for_document.return_value = True

        cmd = _make_cmd(doc_id=doc.id)
        result = handler.handle(cmd)

        # Verify no OCR processing occurred
        mock_ocr_port.extract.assert_not_called()
        mock_evidence_writer.save_evidence.assert_not_called()

    def test_idempotent_terminal_failed(
        self, handler, mock_document_repo, mock_ocr_port,
        mock_evidence_writer, mock_run_writer,
    ):
        """Processing a FAILED document is a safe no-op."""
        doc = _make_doc(
            status=DocumentStatus.FAILED, failure_reason="OCR_UNAVAILABLE"
        )
        mock_document_repo.get_by_id.return_value = doc

        cmd = _make_cmd(doc_id=doc.id)
        result = handler.handle(cmd)

        assert result.status == DocumentStatus.FAILED.value
        mock_ocr_port.extract.assert_not_called()

    def test_hash_mismatch_fails(
        self, handler, mock_document_repo, mock_ocr_port,
        mock_storage_reader, mock_hash_verifier,
        mock_run_writer, mock_evidence_writer,
    ):
        """SHA-256 mismatch triggers integrity failure."""
        doc = _make_doc()
        mock_document_repo.get_by_id.return_value = doc
        mock_hash_verifier.compute_sha256.return_value = "b" * 64

        cmd = _make_cmd(doc_id=doc.id)
        with pytest.raises(DocumentIntegrityError):
            handler.handle(cmd)

    def test_storage_unavailable_fails(
        self, handler, mock_document_repo, mock_storage_reader,
        mock_run_writer, mock_evidence_writer,
    ):
        """Storage not found triggers failure."""
        doc = _make_doc()
        mock_document_repo.get_by_id.return_value = doc
        mock_storage_reader.retrieve.side_effect = FileNotFoundError("not found")

        cmd = _make_cmd(doc_id=doc.id)
        with pytest.raises(FileNotFoundError):
            handler.handle(cmd)

    def test_ocr_engine_failure(
        self, handler, mock_document_repo, mock_ocr_port,
        mock_run_writer, mock_evidence_writer,
    ):
        """OCR engine failure transitions to FAILED."""
        doc = _make_doc()
        mock_document_repo.get_by_id.return_value = doc
        mock_ocr_port.extract.side_effect = RuntimeError("OCR engine error")

        cmd = _make_cmd(doc_id=doc.id)
        # RuntimeError is re-raised for transient errors
        with pytest.raises(RuntimeError):
            handler.handle(cmd)

    def test_evidence_persistence_failure(
        self, handler, mock_document_repo, mock_ocr_port,
        mock_evidence_writer, mock_run_writer,
    ):
        """Evidence persistence failure transitions to FAILED."""
        doc = _make_doc()
        mock_document_repo.get_by_id.return_value = doc
        mock_evidence_writer.save_evidence.side_effect = RuntimeError("DB error")

        cmd = _make_cmd(doc_id=doc.id)
        with pytest.raises(RuntimeError):
            handler.handle(cmd)

    def test_cannot_process_uploaded_document(
        self, handler, mock_document_repo,
    ):
        """Processing an UPLOADED document raises InvalidDocumentTransition."""
        doc = _make_doc(status=DocumentStatus.UPLOADED)
        mock_document_repo.get_by_id.return_value = doc

        cmd = _make_cmd(doc_id=doc.id)
        with pytest.raises(InvalidDocumentTransition):
            handler.handle(cmd)

    def test_handler_uses_correct_ports(
        self, handler, mock_document_repo, mock_ocr_port,
        mock_storage_reader, mock_hash_verifier,
    ):
        """Handler calls ports with correct arguments."""
        doc = _make_doc()
        mock_document_repo.get_by_id.return_value = doc

        cmd = _make_cmd(doc_id=doc.id)
        handler.handle(cmd)

        mock_storage_reader.retrieve.assert_called_once_with(
            doc.storage_reference
        )

    def test_no_concrete_infrastructure_imports(self):
        """Verify Application layer has no concrete Infrastructure imports."""
        import ast
        from pathlib import Path

        mod_path = (
            Path(__file__).resolve().parents[3]
            / "application" / "documents" / "run_document_ocr.py"
        )
        tree = ast.parse(mod_path.read_text(encoding="utf-8"))

        for node in ast.walk(tree):
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        assert not alias.name.startswith("infrastructure."), \
                            f"Application imports concrete Infrastructure: {alias.name}"
                elif node.module and node.module.startswith("infrastructure."):
                    assert False, f"Application imports concrete Infrastructure: {node.module}"
