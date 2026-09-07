"""Document storage adapter — infrastructure implementation of IDocumentStorage.

Uses CloudinaryAdapter for actual file storage.  The Domain does not
know about Cloudinary — it only sees opaque storage references.

SECURITY NOTE (Increment 35):
    The Cloudinary adapter currently returns permanent public URLs.
    For the new canonical Document path, the storage reference is
    treated as an opaque token.  The get_url() method should NOT be
    called for new canonical documents — processing uses retrieve()
    which downloads bytes directly.  A signed-URL mechanism will be
    added when download functionality is implemented.
"""

from __future__ import annotations

import logging
import urllib.request
from io import BytesIO
from typing import IO

from domain.documents.storage_port import IDocumentStorage

from .cloudinary_adapter import CloudinaryAdapter

logger = logging.getLogger(__name__)


class CloudinaryDocumentStorage(IDocumentStorage):
    """Cloudinary-backed document storage adapter."""

    def store(self, file_obj: IO[bytes], folder: str, filename: str) -> str:
        """Store a file on Cloudinary and return the public_id as storage reference.

        Args:
            file_obj: A file-like object opened in binary mode.
            folder: The Cloudinary folder (e.g. "verification_documents/{owner_id}").
            filename: The desired filename (used as public_id base).

        Returns:
            The Cloudinary public_id (opaque storage reference).
        """
        adapter = CloudinaryAdapter()
        # Strip extension from filename for public_id
        public_id = filename.rsplit(".", 1)[0] if "." in filename else filename
        result = adapter.upload_file(
            file_obj,
            folder=folder,
            public_id=public_id,
            resource_type="raw",
        )
        return result["public_id"]

    def delete(self, storage_reference: str) -> None:
        """Delete a file from Cloudinary by its public_id."""
        try:
            adapter = CloudinaryAdapter()
            adapter.delete_image(storage_reference)
        except Exception:
            logger.warning(
                "Failed to delete document from Cloudinary",
                extra={"storage_reference": storage_reference},
            )

    def get_url(self, storage_reference: str) -> str:
        """Return the Cloudinary URL for a stored file.

        NOTE: This returns a permanent public URL.  For signed/private
        URLs, a future increment must extend the CloudinaryAdapter
        to support signed URL generation.

        WARNING: Do NOT use this for new canonical Documents in API
        responses.  The processing pipeline uses retrieve() instead.
        """
        adapter = CloudinaryAdapter()
        resource = adapter.get_resource(storage_reference, resource_type="raw")
        if resource is None:
            raise ValueError(f"Document not found: {storage_reference}")
        return resource.get("secure_url", "")

    def retrieve(self, storage_reference: str) -> IO[bytes]:
        """Retrieve file bytes from Cloudinary by its public_id.

        Downloads the file from Cloudinary and returns it as a BytesIO
        object.  The caller is responsible for closing the returned object.

        Raises:
            FileNotFoundError: If the file does not exist on Cloudinary.
            RuntimeError: If Cloudinary is not configured.
        """
        adapter = CloudinaryAdapter()
        resource = adapter.get_resource(storage_reference, resource_type="raw")
        if resource is None:
            raise FileNotFoundError(
                f"Document not found in storage: {storage_reference}"
            )

        url = resource.get("secure_url", "")
        if not url:
            raise FileNotFoundError(
                f"Document has no URL: {storage_reference}"
            )

        try:
            with urllib.request.urlopen(url) as response:  # noqa: S310 — Cloudinary URL
                content = response.read()
            return BytesIO(content)
        except Exception as exc:
            logger.warning(
                "Failed to download document from Cloudinary.",
                extra={"storage_reference": storage_reference, "url": url},
                exc_info=exc,
            )
            raise FileNotFoundError(
                f"Failed to download document: {storage_reference}"
            ) from exc
