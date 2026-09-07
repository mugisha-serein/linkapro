"""Tests for DjangoValidationRunRepository — infrastructure repository tests."""

import uuid
import pytest
from domain.documents.rdb_validation import (
    ValidationOutcome,
    ValidationRun,
    ValidationRunStatus,
)
from infrastructure.documents.validation_run_repository import (
    DjangoValidationRunRepository,
)

pytestmark = pytest.mark.django_db


@pytest.fixture
def repo():
    return DjangoValidationRunRepository()


def _make_run(**overrides) -> ValidationRun:
    defaults = dict(
        id=uuid.uuid4(),
        document_id=uuid.uuid4(),
        extraction_run_id=uuid.uuid4(),
    )
    defaults.update(overrides)
    return ValidationRun(**defaults)


class TestDjangoValidationRunRepository:
    def test_save_and_retrieve(self, repo):
        run = _make_run()
        saved = repo.save(run)
        assert saved.id == run.id
        retrieved = repo.get_by_id(run.id)
        assert retrieved is not None
        assert retrieved.status == ValidationRunStatus.PENDING

    def test_get_by_id_not_found(self, repo):
        assert repo.get_by_id(uuid.uuid4()) is None

    def test_update_status(self, repo):
        run = _make_run()
        repo.save(run)
        run.start()
        repo.save(run)
        retrieved = repo.get_by_id(run.id)
        assert retrieved.status == ValidationRunStatus.RUNNING

    def test_exists_completed_true(self, repo):
        doc_id = uuid.uuid4()
        run = _make_run(document_id=doc_id)
        repo.save(run)
        run.start()
        run.complete(ValidationOutcome.VALIDATED)
        repo.save(run)
        assert repo.exists_completed_for_document(doc_id, run.id) is True

    def test_exists_completed_false(self, repo):
        doc_id = uuid.uuid4()
        run = _make_run(document_id=doc_id)
        repo.save(run)
        assert repo.exists_completed_for_document(doc_id, run.id) is False

    def test_overall_result_persisted(self, repo):
        run = _make_run()
        repo.save(run)
        run.start()
        run.complete(ValidationOutcome.REJECTED)
        repo.save(run)
        retrieved = repo.get_by_id(run.id)
        assert retrieved.overall_result == ValidationOutcome.REJECTED
