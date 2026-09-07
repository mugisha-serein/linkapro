"""Tests for DocumentProcessingAdapter — infrastructure processing tests."""

import hashlib
import uuid
from io import BytesIO
from unittest.mock import Mock, patch

import pytest

from infrastructure.adapters.document_processing import DocumentProcessingAdapter


# ── Fixtures ──────────────────────────────────────────────────────

@pytest.fixture
def mock_storage():
    return Mock()


@pytest.fixture
def adapter(mock_storage):
    return DocumentProcessingAdapter(storage=mock_storage)


# ── Tests ─────────────────────────────────────────────────────────

class TestDocumentProcessingAdapter:
    def test_successful_processing(self, adapter, mock_storage):
        """All checks pass: storage access, integrity, readability."""
        content = b"test document content"
        expected_hash = hashlib.sha256(content).hexdigest()
        mock_storage.retrieve.return_value = BytesIO(content)

        result = adapter.process(
            storage_reference="test-ref",
            expected_sha256=expected_hash,
        )

        assert result.storage_access is True
        assert result.integrity_check is True
        assert result.file_readable is True
        assert result.failure_code is None

    def test_storage_file_not_found(self, adapter, mock_storage):
        """Storage raises FileNotFoundError."""
        mock_storage.retrieve.side_effect = FileNotFoundError("not found")

        result = adapter.process(
            storage_reference="missing-ref",
            expected_sha256="a" * 64,
        )

        assert result.storage_access is False
        assert result.integrity_check is False
        assert result.file_readable is False
        assert result.failure_code == "STORAGE_UNAVAILABLE"

    def test_storage_generic_exception(self, adapter, mock_storage):
        """Storage raises a generic exception (timeout, connection error, etc.)."""
        mock_storage.retrieve.side_effect = ConnectionError("timeout")

        result = adapter.process(
            storage_reference="test-ref",
            expected_sha256="a" * 64,
        )

        assert result.storage_access is False
        assert result.failure_code == "STORAGE_UNAVAILABLE"

    def test_empty_file(self, adapter, mock_storage):
        """File exists but is empty."""
        mock_storage.retrieve.return_value = BytesIO(b"")

        result = adapter.process(
            storage_reference="test-ref",
            expected_sha256="a" * 64,
        )

        assert result.storage_access is True
        assert result.integrity_check is False
        assert result.file_readable is False
        assert result.failure_code == "DOCUMENT_READ_FAILURE"

    def test_integrity_mismatch(self, adapter, mock_storage):
        """File content doesn't match expected SHA-256."""
        content = b"original content"
        wrong_hash = "b" * 64
        mock_storage.retrieve.return_value = BytesIO(content)

        result = adapter.process(
            storage_reference="test-ref",
            expected_sha256=wrong_hash,
        )

        assert result.storage_access is True
        assert result.integrity_check is False
        assert result.file_readable is True
        assert result.failure_code == "DOCUMENT_INTEGRITY_MISMATCH"

    def test_read_exception(self, adapter, mock_storage):
        """Reading file raises an exception."""
        broken_file = Mock()
        broken_file.read.side_effect = IOError("read error")
        mock_storage.retrieve.return_value = broken_file

        result = adapter.process(
            storage_reference="test-ref",
            expected_sha256="a" * 64,
        )

        assert result.storage_access is True
        assert result.integrity_check is False
        assert result.file_readable is False
        assert result.failure_code == "DOCUMENT_READ_FAILURE"

    def test_hash_comparison_is_case_insensitive(self, adapter, mock_storage):
        """Hash comparison normalizes to lowercase."""
        content = b"test content"
        expected_hash = hashlib.sha256(content).hexdigest().upper()
        mock_storage.retrieve.return_value = BytesIO(content)

        result = adapter.process(
            storage_reference="test-ref",
            expected_sha256=expected_hash,
        )

        assert result.integrity_check is True

    def test_large_file_processing(self, adapter, mock_storage):
        """Processing a large file works correctly."""
        content = b"x" * (1024 * 1024)  # 1MB
        expected_hash = hashlib.sha256(content).hexdigest()
        mock_storage.retrieve.return_value = BytesIO(content)

        result = adapter.process(
            storage_reference="test-ref",
            expected_sha256=expected_hash,
        )

        assert result.storage_access is True
        assert result.integrity_check is True
        assert result.file_readable is True
