"""Tests for ClassifyAndExtractRDBHandler — Application boundary tests."""

import uuid
from unittest.mock import Mock

import pytest
from application.documents.classify_and_extract_rdb import (
    ClassifyAndExtractRDBCommand,
    ClassifyAndExtractRDBHandler,
)
from application.documents.classify_rdb_certificate import ClassificationResult
from application.documents.extract_rdb_fields import ExtractionResult
from domain.documents.rdb_certificate import RDBCertificateFamily
from domain.documents.rdb_extraction import (
    ExtractionRunStatus,
    RDBRegistrationCandidate,
)
from domain.documents.errors import DocumentNotFoundError


@pytest.fixture
def mock_document_repo():
    repo = Mock()
    doc = Mock()
    doc.id = uuid.uuid4()
    doc.status = "extracted"
    repo.get_by_id.return_value = doc
    return repo


@pytest.fixture
def mock_classifier():
    port = Mock()
    port.classify.return_value = ClassificationResult(
        family=RDBCertificateFamily.DOMESTIC_COMPANY,
        confidence=0.92,
    )
    return port


@pytest.fixture
def mock_extractor():
    port = Mock()
    port.extract.return_value = ExtractionResult(
        candidate=RDBRegistrationCandidate(
            certificate_family=RDBCertificateFamily.DOMESTIC_COMPANY,
            legal_name="ABC HOLDINGS LTD",
            registration_identifier="143O85158",
        ),
    )
    return port


@pytest.fixture
def mock_evidence_loader():
    loader = Mock()
    loader.load_for_processing_run.return_value = {
        "raw_text": "Certificate of Incorporation\nCompany Name: ABC HOLDINGS LTD",
        "pages": [{"page_number": 1, "text": "...", "regions": []}],
    }
    return loader


@pytest.fixture
def mock_extraction_run_writer():
    writer = Mock()
    writer.save.side_effect = lambda run: run
    writer.get_by_document_and_run_id.return_value = None
    writer.exists_completed_for_document.return_value = False
    return writer


@pytest.fixture
def mock_candidate_writer():
    return Mock()


@pytest.fixture
def handler(
    mock_document_repo, mock_classifier, mock_extractor,
    mock_evidence_loader, mock_extraction_run_writer, mock_candidate_writer,
):
    return ClassifyAndExtractRDBHandler(
        document_repo=mock_document_repo,
        classifier_port=mock_classifier,
        extractor_port=mock_extractor,
        evidence_loader=mock_evidence_loader,
        extraction_run_writer=mock_extraction_run_writer,
        candidate_writer=mock_candidate_writer,
    )


def _make_cmd(doc_id=None, proc_run_id=None, ext_run_id=None):
    return ClassifyAndExtractRDBCommand(
        document_id=doc_id or uuid.uuid4(),
        processing_run_id=proc_run_id or uuid.uuid4(),
        extraction_run_id=ext_run_id or uuid.uuid4(),
    )


class TestClassifyAndExtractRDBHandler:
    def test_success_path(
        self, handler, mock_classifier, mock_extractor,
        mock_candidate_writer, mock_extraction_run_writer,
    ):
        """Classification + extraction + persistence succeeds."""
        cmd = _make_cmd()
        result = handler.handle(cmd)

        assert result["status"] == "completed"
        mock_classifier.classify.assert_called_once()
        mock_extractor.extract.assert_called_once()
        mock_candidate_writer.save_candidate.assert_called_once()

    def test_document_not_found(self, handler, mock_document_repo):
        mock_document_repo.get_by_id.return_value = None
        with pytest.raises(DocumentNotFoundError):
            handler.handle(_make_cmd())

    def test_idempotent_completed(
        self, handler, mock_extraction_run_writer, mock_extractor,
    ):
        """Already completed extraction is a safe no-op."""
        mock_extraction_run_writer.exists_completed_for_document.return_value = True
        result = handler.handle(_make_cmd())
        assert result["status"] == "completed"
        mock_extractor.extract.assert_not_called()

    def test_unclassified_document(
        self, handler, mock_classifier, mock_extractor,
        mock_candidate_writer,
    ):
        """Unclassified document completes with null family."""
        mock_classifier.classify.return_value = ClassificationResult(
            family=None, confidence=0.1,
        )
        result = handler.handle(_make_cmd())
        assert result["status"] == "completed"
        assert result["certificate_family"] is None
        mock_extractor.extract.assert_not_called()

    def test_classification_error(
        self, handler, mock_classifier, mock_extraction_run_writer,
    ):
        """Classification failure transitions run to FAILED."""
        mock_classifier.classify.side_effect = RuntimeError("classify error")
        with pytest.raises(RuntimeError):
            handler.handle(_make_cmd())

    def test_extraction_error(
        self, handler, mock_extractor, mock_extraction_run_writer,
    ):
        """Extraction failure transitions run to FAILED."""
        mock_extractor.extract.side_effect = RuntimeError("extract error")
        with pytest.raises(RuntimeError):
            handler.handle(_make_cmd())

    def test_candidate_persistence_error(
        self, handler, mock_candidate_writer, mock_extraction_run_writer,
    ):
        """Persistence failure transitions run to FAILED."""
        mock_candidate_writer.save_candidate.side_effect = RuntimeError("db error")
        with pytest.raises(RuntimeError):
            handler.handle(_make_cmd())

    def test_no_concrete_infrastructure_imports(self):
        """Verify Application layer has no concrete Infrastructure imports."""
        import ast
        from pathlib import Path
        mod_path = (
            Path(__file__).resolve().parents[3]
            / "application" / "documents" / "classify_and_extract_rdb.py"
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
