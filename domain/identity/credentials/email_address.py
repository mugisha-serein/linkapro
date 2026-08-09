"""Email address value object."""
import re
from dataclasses import dataclass


class InvalidEmailError(ValueError):
    pass


# Local part: RFC-5322 atom characters; dots are allowed only between atoms
# (leading/trailing/consecutive dots are rejected by _is_valid), max 64 chars.
_LOCAL_PART_RE = re.compile(r"^[a-z0-9_.+-]+$")
# Domain label: alphanumeric, with hyphens only inside the label (no leading or
# trailing hyphen, no empty label), max 63 chars per label.
_DOMAIN_LABEL_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]*[a-z0-9])?$")


@dataclass(frozen=True)
class Email:
    """Validated email address value object."""
    value: str

    def __post_init__(self) -> None:
        normalized = self.value.strip().lower()
        object.__setattr__(self, "value", normalized)
        if len(normalized) > 254:
            raise InvalidEmailError("Email is too long")
        if not self._is_valid(normalized):
            raise InvalidEmailError("Invalid email")

    @staticmethod
    def _is_valid(email: str) -> bool:
        local_part, separator, domain = email.rpartition("@")
        if not separator or not local_part or not domain:
            return False
        if len(local_part) > 64:
            return False
        if local_part.startswith(".") or local_part.endswith(".") or ".." in local_part:
            return False
        if not _LOCAL_PART_RE.fullmatch(local_part):
            return False
        if domain.startswith(".") or domain.endswith(".") or ".." in domain:
            return False
        labels = domain.split(".")
        if len(labels) < 2:
            # Require a dot-separated domain; single-label addresses such as
            # "a@localhost" are intentionally rejected.
            return False
        if any(not _DOMAIN_LABEL_RE.fullmatch(label) or len(label) > 63 for label in labels):
            return False
        return True

    def __str__(self) -> str:
        return self.value
