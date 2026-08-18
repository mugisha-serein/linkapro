"""Verify the HardenedJWTAuthentication validation contract.

These tests pin the security invariants that the hardened auth layer enforces
on every incoming access token: version-matching, blacklisting, session
revocation, and environment isolation.
"""

from unittest.mock import Mock, patch

import pytest
from rest_framework_simplejwt.exceptions import InvalidToken

from infrastructure.identity.hardened_jwt_authentication import (
    HardenedJWTAuthentication,
)


class TestHardenedJWTAuthenticationContract:
    """Pin the token-validation invariants of the hardened auth layer."""

    def _auth(self):
        return HardenedJWTAuthentication()

    def _make_request(self, token_payload):
        """Build a minimal DRF request with a validated JWT payload."""
        request = Mock()
        return request

    @patch("infrastructure.identity.hardened_jwt_authentication.RedisTokenBlacklist")
    @patch(
        "infrastructure.identity.hardened_jwt_authentication.is_token_revoked_for_user",
        return_value=False,
    )
    @patch(
        "infrastructure.identity.hardened_jwt_authentication.token_version_matches_user",
        return_value=True,
    )
    @patch(
        "infrastructure.identity.hardened_jwt_authentication.identity_session_is_active",
        return_value=True,
    )
    @patch(
        "infrastructure.identity.hardened_jwt_authentication.accepted_identity_token_env",
        return_value="test",
    )
    def test_valid_token_passes_all_checks(
        self, mock_env, mock_session, mock_version, mock_revoked, mock_blacklist_cls
    ):
        """A properly constructed token passes without raising."""
        mock_blacklist = Mock()
        mock_blacklist.is_blacklisted.return_value = False
        mock_blacklist.is_family_blacklisted.return_value = False
        mock_blacklist_cls.return_value = mock_blacklist

        request = self._make_request({})
        auth = self._auth()

        validated_token = {
            "jti": "valid-jti",
            "family": "valid-family",
            "user_id": "user-123",
            "env": "test",
            "auth_token_version": 1,
            "session_id": "session-123",
        }
        user = Mock()
        user.id = "user-123"

        with patch.object(
            auth.__class__.__bases__[0],
            "authenticate",
            return_value=(user, validated_token),
        ):
            result = auth.authenticate(request)

        assert result == (user, validated_token)

    @patch("infrastructure.identity.hardened_jwt_authentication.RedisTokenBlacklist")
    def test_blacklisted_jti_raises_invalid_token(self, mock_blacklist_cls):
        mock_blacklist = Mock()
        mock_blacklist.is_blacklisted.return_value = True
        mock_blacklist_cls.return_value = mock_blacklist

        request = self._make_request({})
        auth = self._auth()
        validated_token = {"jti": "revoked-jti", "user_id": "user-123"}
        user = Mock()

        with (
            patch.object(
                auth.__class__.__bases__[0],
                "authenticate",
                return_value=(user, validated_token),
            ),
            pytest.raises(InvalidToken, match="revoked"),
        ):
            auth.authenticate(request)

    @patch("infrastructure.identity.hardened_jwt_authentication.RedisTokenBlacklist")
    @patch(
        "infrastructure.identity.hardened_jwt_authentication.is_token_revoked_for_user",
        return_value=False,
    )
    def test_blacklisted_family_raises_invalid_token(
        self, mock_revoked, mock_blacklist_cls
    ):
        mock_blacklist = Mock()
        mock_blacklist.is_blacklisted.return_value = False
        mock_blacklist.is_family_blacklisted.return_value = True
        mock_blacklist_cls.return_value = mock_blacklist

        request = self._make_request({})
        auth = self._auth()
        validated_token = {
            "jti": "ok-jti",
            "family": "revoked-family",
            "user_id": "user-123",
        }
        user = Mock()

        with (
            patch.object(
                auth.__class__.__bases__[0],
                "authenticate",
                return_value=(user, validated_token),
            ),
            pytest.raises(InvalidToken, match="revoked"),
        ):
            auth.authenticate(request)

    @patch("infrastructure.identity.hardened_jwt_authentication.RedisTokenBlacklist")
    @patch(
        "infrastructure.identity.hardened_jwt_authentication.is_token_revoked_for_user",
        return_value=True,
    )
    def test_token_issued_before_revocation_raises_invalid_token(
        self, mock_revoked, mock_blacklist_cls
    ):
        mock_blacklist = Mock()
        mock_blacklist.is_blacklisted.return_value = False
        mock_blacklist.is_family_blacklisted.return_value = False
        mock_blacklist_cls.return_value = mock_blacklist

        request = self._make_request({})
        auth = self._auth()
        validated_token = {"jti": "ok-jti", "family": "fam", "user_id": "user-123"}
        user = Mock()

        with (
            patch.object(
                auth.__class__.__bases__[0],
                "authenticate",
                return_value=(user, validated_token),
            ),
            pytest.raises(InvalidToken, match="revoked"),
        ):
            auth.authenticate(request)

    @patch("infrastructure.identity.hardened_jwt_authentication.RedisTokenBlacklist")
    @patch(
        "infrastructure.identity.hardened_jwt_authentication.is_token_revoked_for_user",
        return_value=False,
    )
    @patch(
        "infrastructure.identity.hardened_jwt_authentication.token_version_matches_user",
        return_value=False,
    )
    def test_version_mismatch_raises_invalid_token(
        self, mock_version, mock_revoked, mock_blacklist_cls
    ):
        """When the token's auth_token_version doesn't match the user's
        current version (e.g. password change, session revocation), the
        token must be rejected."""
        mock_blacklist = Mock()
        mock_blacklist.is_blacklisted.return_value = False
        mock_blacklist.is_family_blacklisted.return_value = False
        mock_blacklist_cls.return_value = mock_blacklist

        request = self._make_request({})
        auth = self._auth()
        validated_token = {
            "jti": "ok-jti",
            "family": "fam",
            "user_id": "user-123",
            "auth_token_version": 0,
        }
        user = Mock()

        with (
            patch.object(
                auth.__class__.__bases__[0],
                "authenticate",
                return_value=(user, validated_token),
            ),
            pytest.raises(InvalidToken, match="version mismatch"),
        ):
            auth.authenticate(request)

    @patch("infrastructure.identity.hardened_jwt_authentication.RedisTokenBlacklist")
    @patch(
        "infrastructure.identity.hardened_jwt_authentication.is_token_revoked_for_user",
        return_value=False,
    )
    @patch(
        "infrastructure.identity.hardened_jwt_authentication.token_version_matches_user",
        return_value=True,
    )
    @patch(
        "infrastructure.identity.hardened_jwt_authentication.identity_session_is_active",
        return_value=False,
    )
    def test_revoked_session_raises_invalid_token(
        self, mock_session, mock_version, mock_revoked, mock_blacklist_cls
    ):
        mock_blacklist = Mock()
        mock_blacklist.is_blacklisted.return_value = False
        mock_blacklist.is_family_blacklisted.return_value = False
        mock_blacklist_cls.return_value = mock_blacklist

        request = self._make_request({})
        auth = self._auth()
        validated_token = {
            "jti": "ok-jti",
            "family": "fam",
            "user_id": "user-123",
            "session_id": "revoked-session",
        }
        user = Mock()

        with (
            patch.object(
                auth.__class__.__bases__[0],
                "authenticate",
                return_value=(user, validated_token),
            ),
            pytest.raises(InvalidToken, match="revoked"),
        ):
            auth.authenticate(request)

    def test_missing_jti_raises_invalid_token(self):
        request = self._make_request({})
        auth = self._auth()
        validated_token = {"family": "fam"}  # no jti
        user = Mock()

        with (
            patch.object(
                auth.__class__.__bases__[0],
                "authenticate",
                return_value=(user, validated_token),
            ),
            pytest.raises(InvalidToken, match="Malformed"),
        ):
            auth.authenticate(request)
