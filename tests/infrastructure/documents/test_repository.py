"""Tests for DjangoDocumentRepository — infrastructure repository tests."""

import uuid

import pytest

from domain.documents.document import Document
from domain.documents.document_status import DocumentStatus
from domain.documents.document_type import DocumentType
from domain.documents.hash_value import SHA256Hash
from infrastructure.documents.repository import DjangoDocumentRepository

pytestmark = pytest.mark.django_db


@pytest.fixture
def repo():
    return DjangoDocumentRepository()


def _make_doc(**overrides) -> Document:
    defaults = dict(
        id=uuid.uuid4(),
        owner_id=uuid.uuid4(),
        document_type=DocumentType.BUSINESS_REGISTRATION,
        original_filename="reg_cert.pdf",
        mime_type="application/pdf",
        file_size=1024,
        storage_reference="vendor_verification_documents/test-123",
        sha256=SHA256Hash("a" * 64),
    )
    defaults.update(overrides)
    return Document(**defaults)


class TestDjangoDocumentRepository:
    def test_save_and_retrieve(self, repo):
        doc = _make_doc()
        saved = repo.save(doc)
        assert saved.id == doc.id

        retrieved = repo.get_by_id(doc.id)
        assert retrieved is not None
        assert retrieved.document_type == DocumentType.BUSINESS_REGISTRATION
        assert retrieved.sha256.value == "a" * 64
        assert retrieved.status == DocumentStatus.UPLOADED

    def test_get_by_id_not_found(self, repo):
        result = repo.get_by_id(uuid.uuid4())
        assert result is None

    def test_get_by_owner(self, repo):
        owner_id = uuid.uuid4()
        repo.save(_make_doc(owner_id=owner_id, original_filename="doc1.pdf"))
        repo.save(_make_doc(owner_id=owner_id, original_filename="doc2.pdf"))
        docs = repo.get_by_owner(owner_id)
        assert len(docs) == 2

    def test_get_by_owner_excludes_other_owners(self, repo):
        owner1 = uuid.uuid4()
        owner2 = uuid.uuid4()
        repo.save(_make_doc(owner_id=owner1))
        repo.save(_make_doc(owner_id=owner2))
        assert len(repo.get_by_owner(owner1)) == 1
        assert len(repo.get_by_owner(owner2)) == 1

    def test_update_status(self, repo):
        doc = _make_doc()
        repo.save(doc)
        doc.queue()
        repo.save(doc)
        retrieved = repo.get_by_id(doc.id)
        assert retrieved.status == DocumentStatus.QUEUED

    def test_exists_by_hash_true(self, repo):
        owner_id = uuid.uuid4()
        repo.save(_make_doc(owner_id=owner_id))
        assert repo.exists_by_hash(owner_id, "a" * 64) is True

    def test_exists_by_hash_false_wrong_owner(self, repo):
        owner_id = uuid.uuid4()
        repo.save(_make_doc(owner_id=owner_id))
        assert repo.exists_by_hash(uuid.uuid4(), "a" * 64) is False

    def test_exists_by_hash_false_wrong_hash(self, repo):
        owner_id = uuid.uuid4()
        repo.save(_make_doc(owner_id=owner_id))
        assert repo.exists_by_hash(owner_id, "b" * 64) is False

    def test_domain_to_orm_mapping(self, repo):
        doc = _make_doc(
            document_type=DocumentType.TAX_CERTIFICATE,
            status="uploaded",
            sha256=SHA256Hash("c" * 64),
            file_size=2048,
            storage_reference="some/reference",
        )
        saved = repo.save(doc)
        retrieved = repo.get_by_id(saved.id)
        assert retrieved.document_type == DocumentType.TAX_CERTIFICATE
        assert retrieved.file_size == 2048
        assert retrieved.storage_reference == "some/reference"
        assert retrieved.sha256.value == "c" * 64

    def test_hash_persisted_correctly(self, repo):
        h = "d" * 64
        doc = _make_doc(sha256=SHA256Hash(h))
        repo.save(doc)
        retrieved = repo.get_by_id(doc.id)
        assert retrieved.sha256.value == h
        assert len(retrieved.sha256.value) == 64

    # ── Processing tracking fields tests ──────────────────────────
    def test_processing_fields_persisted(self, repo):
        job_id = uuid.uuid4()
        doc = _make_doc()
        repo.save(doc)
        doc.queue()
        doc.start_processing(job_id=job_id)
        repo.save(doc)
        retrieved = repo.get_by_id(doc.id)
        assert retrieved.processing_job_id == job_id
        assert retrieved.processing_started_at is not None
        assert retrieved.extracted_at is None

    def test_extracted_at_persisted(self, repo):
        doc = _make_doc()
        repo.save(doc)
        doc.queue()
        doc.start_processing()
        repo.save(doc)
        doc.mark_extracted()
        repo.save(doc)
        retrieved = repo.get_by_id(doc.id)
        assert retrieved.status == DocumentStatus.EXTRACTED
        assert retrieved.extracted_at is not None

    def test_extracted_status_persisted(self, repo):
        doc = _make_doc()
        repo.save(doc)
        doc.queue()
        doc.start_processing()
        doc.mark_extracted()
        repo.save(doc)
        retrieved = repo.get_by_id(doc.id)
        assert retrieved.status == DocumentStatus.EXTRACTED

    def test_get_by_id_for_update(self, repo):
        doc = _make_doc()
        repo.save(doc)
        retrieved = repo.get_by_id_for_update(doc.id)
        assert retrieved is not None
        assert retrieved.id == doc.id

    def test_get_by_id_for_update_not_found(self, repo):
        result = repo.get_by_id_for_update(uuid.uuid4())
        assert result is None

    def test_processing_job_id_none_by_default(self, repo):
        doc = _make_doc()
        repo.save(doc)
        retrieved = repo.get_by_id(doc.id)
        assert retrieved.processing_job_id is None
        assert retrieved.processing_started_at is None
        assert retrieved.extracted_at is None
