"""Domain events raised by the collaboration aggregate."""


class CollaboratorInvited:
    """Raised when a collaborator is invited to an event."""

    def __init__(self, event_id, user_id, role, invited_by_id):
        self.event_id = event_id
        self.user_id = user_id
        self.role = role
        self.invited_by_id = invited_by_id


class CollaboratorRemoved:
    """Raised when a collaborator is soft-deleted."""

    def __init__(self, event_id, user_id, removed_by_id):
        self.event_id = event_id
        self.user_id = user_id
        self.removed_by_id = removed_by_id


class CollaboratorRoleChanged:
    """Raised when a collaborator's role is updated."""

    def __init__(self, event_id, user_id, old_role, new_role):
        self.event_id = event_id
        self.user_id = user_id
        self.old_role = old_role
        self.new_role = new_role
