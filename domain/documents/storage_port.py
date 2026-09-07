"""Storage port for original document files.

This is a domain-level abstraction.  Infrastructure implements it with
Cloudinary or any other storage backend.  The Application layer depends
on this port, never on the concrete adapter.

The port returns opaque storage references — the Domain does not know
whether files live on Cloudinary, S3, or local disk.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import IO


class IDocumentStorage(ABC):
    """Abstract storage port for original document files."""

    @abstractmethod
    def store(self, file_obj: IO[bytes], folder: str, filename: str) -> str:
        """Store a file and return an opaque storage reference.

        Args:
            file_obj: A file-like object opened in binary mode.
            folder: The storage folder/prefix.
            filename: The desired filename (may be adjusted by the adapter).

        Returns:
            An opaque storage reference string (e.g. Cloudinary public_id
            or a relative path).  The Domain treats this as an opaque token.
        """

    @abstractmethod
    def delete(self, storage_reference: str) -> None:
        """Delete a file by its storage reference."""

    @abstractmethod
    def get_url(self, storage_reference: str) -> str:
        """Return a URL for the stored file.
        
        The adapter decides whether this is a signed URL, a permanent
        public URL, or any other scheme.  The Domain does not assume
        permanence or public accessibility.
        """

    @abstractmethod
    def retrieve(self, storage_reference: str) -> IO[bytes]:
        """Retrieve file bytes by storage reference.

        Returns a file-like object opened in binary mode.
        The caller is responsible for closing it.

        Raises:
            FileNotFoundError: If the file does not exist in storage.
        """
