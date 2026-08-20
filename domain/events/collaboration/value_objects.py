"""Value objects for the collaboration aggregate."""

from enum import Enum


class CollaboratorRole(str, Enum):
    CO_PLANNER = "co_planner"
    VENDOR_READ = "vendor_read"
