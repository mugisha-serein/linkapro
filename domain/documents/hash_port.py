"""Hash computation port — abstract interface for file hashing.

Infrastructure implements this with hashlib.  The Domain does not
import hashlib or any file-handling library.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import IO


class IHashService(ABC):
    """Abstract hash computation service."""

    @abstractmethod
    def compute_sha256(self, file_obj: IO[bytes]) -> str:
        """Compute SHA-256 of the file contents.

        Args:
            file_obj: A file-like object opened in binary mode.
                      Must be seekable (the implementation may seek
                      back to position 0 after reading).

        Returns:
            A 64-character lowercase hexadecimal SHA-256 digest string.
        """
