"""Password change policy — one collaborator for the password-reuse check.

``User.change_password()`` used to smuggle ``plain_password``,
``password_history``, and ``password_verifier`` through three optional kwargs,
with the "all or nothing" invariant enforced by a manual ``ValueError``.
``PasswordChangePolicy`` bundles the trio (T3): the aggregate now takes a
single collaborator, and because all three fields are required at
construction, a partially-specified reuse check cannot even be expressed.
"""

from __future__ import annotations

from dataclasses import dataclass

from .password_history import PasswordHistory, PasswordVerifier
from .plain_password import PlainPassword


@dataclass(frozen=True)
class PasswordChangePolicy:
    """Everything the password-reuse check needs.

    ``history`` holds the recent password hashes, ``candidate`` is the plain
    password being set, and ``verifier`` is the strategy that compares a
    candidate against a stored hash.
    """

    history: PasswordHistory
    candidate: PlainPassword
    verifier: PasswordVerifier

    def ensure_not_reused(self) -> None:
        """Raise ``PasswordReuseError`` if ``candidate`` matches any entry in
        ``history`` (delegates to ``PasswordHistory.ensure_not_reused``)."""
        self.history.ensure_not_reused(self.candidate, self.verifier)


__all__ = ["PasswordChangePolicy"]
