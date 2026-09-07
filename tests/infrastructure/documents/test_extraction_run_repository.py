"""Tests for DjangoExtractionRunRepository — infrastructure repository tests."""

import uuid
import pytest
from domain.documents.rdb_certificate import RDBCertificateFamily
from domain.documents.rdb_extraction import ExtractionRun, ExtractionRunStatus
from infrastructure.documents.extraction_run_repository import (
    DjangoExtractionRunRepository,
)

pytestmark = pytest.mark.django_db


@pytest.fixture
def repo():
    return DjangoExtractionRunRepository()


def _make_run(**overrides) -> ExtractionRun:
    defaults = dict(
        id=uuid.uuid4(),
        document_id=uuid.uuid4(),
        processing_run_id=uuid.uuid4(),
    )
    defaults.update(overrides)
    return ExtractionRun(**defaults)


class TestDjangoExtractionRunRepository:
    def test_save_and_retrieve(self, repo):
        run = _make_run()
        saved = repo.save(run)
        assert saved.id == run.id
        retrieved = repo.get_by_id(run.id)
        assert retrieved is not None
        assert retrieved.status == ExtractionRunStatus.PENDING

    def test_get_by_id_not_found(self, repo):
        assert repo.get_by_id(uuid.uuid4()) is None

    def test_get_by_document_and_run_id(self, repo):
        doc_id = uuid.uuid4()
        run = _make_run(document_id=doc_id)
        repo.save(run)
        retrieved = repo.get_by_document_and_run_id(doc_id, run.id)
        assert retrieved is not None

    def test_update_status(self, repo):
        run = _make_run()
        repo.save(run)
        run.start()
        repo.save(run)
        retrieved = repo.get_by_id(run.id)
        assert retrieved.status == ExtractionRunStatus.RUNNING

    def test_exists_completed_true(self, repo):
        doc_id = uuid.uuid4()
        run = _make_run(document_id=doc_id)
        repo.save(run)
        run.start()
        run.complete()
        repo.save(run)
        assert repo.exists_completed_for_document(doc_id, run.id) is True

    def test_exists_completed_false(self, repo):
        doc_id = uuid.uuid4()
        run = _make_run(document_id=doc_id)
        repo.save(run)
        assert repo.exists_completed_for_document(doc_id, run.id) is False

    def test_certificate_family_persisted(self, repo):
        run = _make_run(certificate_family=RDBCertificateFamily.ENTERPRISE)
        repo.save(run)
        retrieved = repo.get_by_id(run.id)
        assert retrieved.certificate_family == RDBCertificateFamily.ENTERPRISE
