"""SHA-256 hash computation — infrastructure implementation.

Computes SHA-256 from file bytes using streaming/chunked reading
to avoid loading entire files into memory.
"""

from __future__ import annotations

import hashlib
from typing import IO

from domain.documents.hash_port import IHashService

# Read in 64 KB chunks to avoid loading large files entirely into memory.
_CHUNK_SIZE = 65_536


class SHA256HashService(IHashService):
    """Streaming SHA-256 hash computation."""

    def compute_sha256(self, file_obj: IO[bytes]) -> str:
        """Compute SHA-256 of the file contents.

        The file object must be seekable.  After computation, the
        file position is restored to its original position.
        """
        original_position = file_obj.tell() if hasattr(file_obj, "tell") else None
        try:
            if hasattr(file_obj, "seek"):
                file_obj.seek(0)

            hasher = hashlib.sha256()
            while True:
                chunk = file_obj.read(_CHUNK_SIZE)
                if not chunk:
                    break
                hasher.update(chunk)

            return hasher.hexdigest()
        finally:
            if original_position is not None and hasattr(file_obj, "seek"):
                file_obj.seek(original_position)
