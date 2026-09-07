"""Tests for SHA256HashService — infrastructure hash computation."""

import hashlib
from io import BytesIO

import pytest

from infrastructure.adapters.hash_service import SHA256HashService


@pytest.fixture
def hash_service():
    return SHA256HashService()


class TestSHA256HashService:
    def test_empty_file(self, hash_service):
        result = hash_service.compute_sha256(BytesIO(b""))
        expected = hashlib.sha256(b"").hexdigest()
        assert result == expected
        assert len(result) == 64

    def test_known_content(self, hash_service):
        content = b"Hello, world!"
        result = hash_service.compute_sha256(BytesIO(content))
        expected = hashlib.sha256(content).hexdigest()
        assert result == expected

    def test_large_content_streaming(self, hash_service):
        # 1 MB of data
        content = b"x" * (1024 * 1024)
        result = hash_service.compute_sha256(BytesIO(content))
        expected = hashlib.sha256(content).hexdigest()
        assert result == expected

    def test_returns_64_char_hex(self, hash_service):
        result = hash_service.compute_sha256(BytesIO(b"test"))
        assert len(result) == 64
        assert all(c in "0123456789abcdef" for c in result)

    def test_file_position_restored(self, hash_service):
        file_obj = BytesIO(b"test data")
        file_obj.seek(5)
        hash_service.compute_sha256(file_obj)
        assert file_obj.tell() == 5

    def test_deterministic(self, hash_service):
        content = b"deterministic test"
        r1 = hash_service.compute_sha256(BytesIO(content))
        r2 = hash_service.compute_sha256(BytesIO(content))
        assert r1 == r2
