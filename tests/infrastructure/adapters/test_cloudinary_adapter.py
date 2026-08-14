import pytest
from django.test import override_settings

from infrastructure.adapters.cloudinary_adapter import CloudinaryAdapter


@override_settings(
    CLOUDINARY_CLOUD_NAME="",
    CLOUDINARY_API_KEY="",
    CLOUDINARY_API_SECRET="",
)
def test_upload_image_fails_fast_without_fallback():
    adapter = CloudinaryAdapter()
    assert adapter._cloudinary_configured is False

    with pytest.raises(RuntimeError, match="Cloudinary credentials"):
        adapter.upload_image(object(), fallback_to_storage=False)


@override_settings(
    CLOUDINARY_CLOUD_NAME="",
    CLOUDINARY_API_KEY="",
    CLOUDINARY_API_SECRET="",
)
def test_upload_file_fails_fast_when_credentials_missing():
    adapter = CloudinaryAdapter()
    assert adapter._cloudinary_configured is False

    # upload_file has no local-storage fallback (documents/videos must be
    # publicly addressable), so it must raise a clear configuration error
    # instead of an SDK-level crash.
    with pytest.raises(RuntimeError, match="Cloudinary credentials"):
        adapter.upload_file(object(), folder="vendor_verification_documents")


@override_settings(
    CLOUDINARY_CLOUD_NAME="demo",
    CLOUDINARY_API_KEY="key",
    CLOUDINARY_API_SECRET="secret",
)
def test_adapter_reports_configured_when_credentials_present():
    adapter = CloudinaryAdapter()
    assert adapter._cloudinary_configured is True
