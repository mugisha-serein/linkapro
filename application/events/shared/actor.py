"""Event actor value object — identifies the authenticated user.

This module is kept for backward compatibility.  New code should pass
``actor_id: uuid.UUID`` directly in commands rather than wrapping it
in an EventActor.
"""

