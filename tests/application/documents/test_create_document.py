"""Tests for CreateDocumentHandler — Application boundary tests."""

import uuid
from io import BytesIO
from unittest.mock import Mock

import pytest

from application.documents.create_document import CreateDocumentCommand, CreateDocumentHandler
from domain.documents.document_status import DocumentStatus
from domain.documents.document_type import DocumentType
from domain.documents.errors import DocumentAuthorizationError, DocumentValidationError


# ── Fixtures ──────────────────────────────────────────────────────

@pytest.fixture
def mock_document_repo():
    repo = Mock()
    repo.save.side_effect = lambda doc: doc
    repo.exists_by_hash.return_value = False
    return repo


@pytest.fixture
def mock_hash_service():
    svc = Mock()
    svc.compute_sha256.return_value = "a" * 64
    return svc


@pytest.fixture
def mock_storage_service():
    svc = Mock()
    svc.store.return_value = "vendor_verification_documents/test-doc"
    return svc


@pytest.fixture
def mock_event_dispatcher():
    return Mock()


@pytest.fixture
def handler(mock_document_repo, mock_hash_service, mock_storage_service, mock_event_dispatcher):
    return CreateDocumentHandler(
        document_repo=mock_document_repo,
        hash_service=mock_hash_service,
        storage_service=mock_storage_service,
        event_dispatcher=mock_event_dispatcher,
    )


def _make_cmd(**overrides) -> CreateDocumentCommand:
    defaults = dict(
        actor_id=uuid.uuid4(),
        owner_id=None,  # will be set to actor_id
        document_type="business_registration",
        original_filename="reg_cert.pdf",
        mime_type="application/pdf",
        file_size=1024,
        file_obj=BytesIO(b"test content"),
    )
    defaults.update(overrides)
    if defaults["owner_id"] is None:
        defaults["owner_id"] = defaults["actor_id"]
    return CreateDocumentCommand(**defaults)


# ── Tests ─────────────────────────────────────────────────────────

class TestCreateDocumentHandler:
    def test_create_document_success(self, handler, mock_document_repo, mock_hash_service, mock_storage_service, mock_event_dispatcher):
        cmd = _make_cmd()
        result = handler.handle(cmd)

        assert result.status == DocumentStatus.UPLOADED.value
        assert result.document_type == "business_registration"
        assert result.sha256 == "a" * 64
        assert result.storage_reference == "vendor_verification_documents/test-doc"
        mock_document_repo.save.assert_called_once()
        mock_hash_service.compute_sha256.assert_called_once()
        mock_storage_service.store.assert_called_once()

    def test_create_document_emits_event(self, handler, mock_event_dispatcher):
        cmd = _make_cmd()
        handler.handle(cmd)
        mock_event_dispatcher.dispatch.assert_called_once()
        event = mock_event_dispatcher.dispatch.call_args[0][0]
        assert event.sha256 == "a" * 64

    def test_authorization_rejects_different_owner(self, handler):
        cmd = _make_cmd(owner_id=uuid.uuid4())  # different from actor_id
        with pytest.raises(DocumentAuthorizationError, match="not authorized"):
            handler.handle(cmd)

    def test_duplicate_hash_rejected(self, handler, mock_document_repo):
        mock_document_repo.exists_by_hash.return_value = True
        cmd = _make_cmd()
        with pytest.raises(DocumentValidationError, match="identical content"):
            handler.handle(cmd)

    def test_no_concrete_infrastructure_imports(self):
        """Verify Application layer has no concrete Infrastructure imports."""
        import ast
        from pathlib import Path

        mod_path = Path(__file__).resolve().parents[3] / "application" / "documents" / "create_document.py"
        tree = ast.parse(mod_path.read_text(encoding="utf-8"))

        for node in ast.walk(tree):
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        assert not alias.name.startswith("infrastructure."), \
                            f"Application imports concrete Infrastructure: {alias.name}"
                elif node.module and node.module.startswith("infrastructure."):
                    assert False, f"Application imports concrete Infrastructure: {node.module}"

    def test_handler_stores_file_via_port(self, handler, mock_storage_service):
        cmd = _make_cmd()
        handler.handle(cmd)
        mock_storage_service.store.assert_called_once()
        call_kwargs = mock_storage_service.store.call_args
        assert "verification_documents" in call_kwargs[1]["folder"]

    def test_handler_computes_hash_from_file(self, handler, mock_hash_service):
        file_obj = BytesIO(b"real file content")
        cmd = _make_cmd(file_obj=file_obj)
        handler.handle(cmd)
        mock_hash_service.compute_sha256.assert_called_once_with(file_obj)
