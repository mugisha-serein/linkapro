"""Tests for DjangoProcessingRunRepository — infrastructure repository tests."""

import uuid

import pytest

from domain.documents.processing_run import (
    ProcessingRun,
    ProcessingRunStatus,
    ProcessingRunType,
)
from infrastructure.documents.processing_run_repository import (
    DjangoProcessingRunRepository,
)

pytestmark = pytest.mark.django_db


@pytest.fixture
def repo():
    return DjangoProcessingRunRepository()


def _make_run(**overrides) -> ProcessingRun:
    defaults = dict(
        id=uuid.uuid4(),
        document_id=uuid.uuid4(),
        run_type=ProcessingRunType.OCR,
    )
    defaults.update(overrides)
    return ProcessingRun(**defaults)


class TestDjangoProcessingRunRepository:
    def test_save_and_retrieve(self, repo):
        run = _make_run()
        saved = repo.save(run)
        assert saved.id == run.id

        retrieved = repo.get_by_id(run.id)
        assert retrieved is not None
        assert retrieved.run_type == ProcessingRunType.OCR
        assert retrieved.status == ProcessingRunStatus.PENDING

    def test_get_by_id_not_found(self, repo):
        result = repo.get_by_id(uuid.uuid4())
        assert result is None

    def test_get_by_document(self, repo):
        doc_id = uuid.uuid4()
        repo.save(_make_run(document_id=doc_id))
        repo.save(_make_run(document_id=doc_id))
        runs = repo.get_by_document(doc_id)
        assert len(runs) == 2

    def test_get_by_document_excludes_other_docs(self, repo):
        doc1 = uuid.uuid4()
        doc2 = uuid.uuid4()
        repo.save(_make_run(document_id=doc1))
        repo.save(_make_run(document_id=doc2))
        assert len(repo.get_by_document(doc1)) == 1
        assert len(repo.get_by_document(doc2)) == 1

    def test_get_by_document_and_run_id(self, repo):
        doc_id = uuid.uuid4()
        run = _make_run(document_id=doc_id)
        repo.save(run)
        retrieved = repo.get_by_document_and_run_id(doc_id, run.id)
        assert retrieved is not None
        assert retrieved.id == run.id

    def test_get_by_document_and_run_id_wrong_doc(self, repo):
        run = _make_run()
        repo.save(run)
        result = repo.get_by_document_and_run_id(uuid.uuid4(), run.id)
        assert result is None

    def test_update_status(self, repo):
        run = _make_run()
        repo.save(run)
        run.start()
        repo.save(run)
        retrieved = repo.get_by_id(run.id)
        assert retrieved.status == ProcessingRunStatus.RUNNING

    def test_exists_completed_true(self, repo):
        doc_id = uuid.uuid4()
        run = _make_run(document_id=doc_id)
        repo.save(run)
        run.start()
        run.complete()
        repo.save(run)
        assert repo.exists_completed_for_document(doc_id, run.id) is True

    def test_exists_completed_false_not_completed(self, repo):
        doc_id = uuid.uuid4()
        run = _make_run(document_id=doc_id)
        repo.save(run)
        assert repo.exists_completed_for_document(doc_id, run.id) is False

    def test_exists_completed_false_wrong_run(self, repo):
        doc_id = uuid.uuid4()
        run = _make_run(document_id=doc_id)
        repo.save(run)
        run.start()
        run.complete()
        repo.save(run)
        assert repo.exists_completed_for_document(doc_id, uuid.uuid4()) is False

    def test_metadata_persisted(self, repo):
        run = _make_run(metadata={"key": "value"})
        repo.save(run)
        retrieved = repo.get_by_id(run.id)
        assert retrieved.metadata == {"key": "value"}

    def test_language_persisted(self, repo):
        run = _make_run(language="fra")
        repo.save(run)
        retrieved = repo.get_by_id(run.id)
        assert retrieved.language == "fra"

    def test_error_fields_persisted(self, repo):
        run = _make_run()
        repo.save(run)
        run.start()
        run.fail("OCR_UNAVAILABLE", "Engine not found")
        repo.save(run)
        retrieved = repo.get_by_id(run.id)
        assert retrieved.error_code == "OCR_UNAVAILABLE"
        assert retrieved.error_message == "Engine not found"
