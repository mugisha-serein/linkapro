"""Shared validators for event models."""

from urllib.parse import urlparse

from django.core.exceptions import ValidationError

ALLOWED_URL_SCHEMES = ("https",)
ALLOWED_URL_HOSTS = (
    "res.cloudinary.com",  # Cloudinary default
    "media.cloudinary.com",  # Cloudinary media
)


def validate_secure_url(value: str) -> None:
    """Reject non-HTTPS URLs and (optionally) non-whitelisted hosts.

    If ``ALLOWED_URL_HOSTS`` is non-empty only those hosts are accepted.
    Set ``ALLOWED_URL_HOSTS`` to an empty tuple to allow any HTTPS host.
    """
    if not value:
        return
    parsed = urlparse(value)
    if parsed.scheme not in ALLOWED_URL_SCHEMES:
        raise ValidationError(
            "Only HTTPS URLs are allowed.",
            code="insecure_url",
        )
    if ALLOWED_URL_HOSTS and parsed.hostname not in ALLOWED_URL_HOSTS:
        raise ValidationError(
            f"URL host must be one of: {', '.join(ALLOWED_URL_HOSTS)}",
            code="disallowed_host",
        )
