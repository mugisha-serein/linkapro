"""Domain events raised by the invitation aggregate."""


class InvitationSent:
    """Raised when an invitation email is dispatched."""

    def __init__(self, guest_id, event_id, guest_email):
        self.guest_id = guest_id
        self.event_id = event_id
        self.guest_email = guest_email


class ReminderSent:
    """Raised when a reminder email is dispatched."""

    def __init__(self, guest_id, event_id, reminder_number):
        self.guest_id = guest_id
        self.event_id = event_id
        self.reminder_number = reminder_number


class RsvpReceived:
    """Raised when a guest submits their RSVP response."""

    def __init__(self, guest_id, event_id, response):
        self.guest_id = guest_id
        self.event_id = event_id
        self.response = response


class InvitationBounced:
    """Raised when an invitation email bounces."""

    def __init__(self, guest_id, event_id, guest_email):
        self.guest_id = guest_id
        self.event_id = event_id
        self.guest_email = guest_email
