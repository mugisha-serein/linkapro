"""Resource-scoped authorization model.

``Permission`` (the existing enum) names a capability; ``Resource`` names
what it applies to. Roles grant permissions over resources — either globally
(no resource), over an entire resource type, or over one specific instance —
so a single capability can be scoped instead of being global.
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass

from .permission import Permission


class InvalidResourceError(ValueError):
    """Raised when a resource identifier does not satisfy the format rules."""


_RESOURCE_TYPE_RE = re.compile(r"^[a-z][a-z0-9]*(?:\.[a-z][a-z0-9]*)*$")


@dataclass(frozen=True)
class Resource:
    """A target that a permission may apply to.

    ``type`` is a lowercase dotted namespace (e.g. ``identity.user``,
    ``events.guest``). ``resource_id`` is the optional specific instance;
    ``None`` means "all instances of this type".
    """

    type: str
    resource_id: str | None = None

    def __post_init__(self) -> None:
        normalized = self.type.strip().lower()
        object.__setattr__(self, "type", normalized)
        if _RESOURCE_TYPE_RE.fullmatch(normalized) is None:
            raise InvalidResourceError(
                "Resource type must be a lowercase dotted identifier "
                "(e.g. 'identity.user')"
            )
        if self.resource_id is not None:
            resource_id = self.resource_id.strip()
            object.__setattr__(self, "resource_id", resource_id)
            if not resource_id:
                raise InvalidResourceError("Resource id cannot be blank")


@dataclass(frozen=True)
class ResourcePermission:
    """A permission granted over a resource.

    ``resource=None`` is a global grant (any target); a resource with
    ``resource_id=None`` grants over the whole type.
    """

    permission: Permission
    resource: Resource | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "permission", Permission(self.permission))


def permission_covers(
    granted: Iterable[ResourcePermission],
    *,
    permission: Permission | str,
    resource: Resource | None = None,
) -> bool:
    """True when a grant matches the permission and reaches the resource.

    Reachability: a global grant (no resource) covers everything; a
    type-wide grant covers any instance of the type; an instance grant
    covers only that exact resource.
    """
    permission = Permission(permission)
    for grant in granted:
        if grant.permission is not permission:
            continue
        if grant.resource is None:
            return True
        if resource is None:
            continue
        if grant.resource.resource_id is None:
            if grant.resource.type == resource.type:
                return True
            continue
        if grant.resource == resource:
            return True
    return False
