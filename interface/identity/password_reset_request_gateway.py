"""Interface-layer gateway for requesting password reset delivery."""

from __future__ import annotations

import uuid

from interface.identity.password_reset_email import request_password_reset_email


class DjangoPasswordResetRequestGateway:
    def request_password_reset(self, user_id: uuid.UUID) -> bool:
        return request_password_reset_email(user_id)


__all__ = ["DjangoPasswordResetRequestGateway"]
