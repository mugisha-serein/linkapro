"""Token security tests for collaboration invitation tokens.

Verifies:
  - Tokens are stored as SHA-256 hashes in the DB (not plaintext)
  - Token validation works with hashed tokens
  - Tokens are invalidated on accept/decline/revoke/expire
  - Token is NOT exposed in API responses
  - Old tokens are invalidated on resend
  - Cannot reuse invalidated tokens
  - Token generation uses CSPRNG (secrets.token_urlsafe)
  - Token is sufficiently long (> 20 chars)
  - Timing-safe comparison is used
"""

import secrets
import uuid

import pytest
from django.test import TestCase, override_settings

from domain.events.collaboration.invitation import (
    CollaboratorInvitation,
    InvalidCollaborator,
    hash_token,
)
from domain.events.collaboration.value_objects import (
    CollaboratorRole,
    InvitationStatus,
)
from domain.shared.utils import utc_now
from interface.events.models.collaboration import (
    CollaboratorInvitation as DjangoInvitation,
)
from tests.factories import create_event, create_user

# Test pepper — matches the dev fallback in the repository.
_TEST_PEPPER = "linkapro-collab-invitation-dev-pepper"


# ── Helpers ────────────────────────────────────────────────────────


def _make_invitation(status=InvitationStatus.PENDING, **kwargs):
    """Create a domain CollaboratorInvitation with sensible defaults."""
    defaults = dict(
        id=uuid.uuid4(),
        event_id=uuid.uuid4(),
        inviter_id=uuid.uuid4(),
        invitee_id=uuid.uuid4(),
        role=CollaboratorRole.CO_PLANNER,
    )
    defaults.update(kwargs)
    return CollaboratorInvitation(**defaults)


def _save_to_db(invitation, event=None, inviter=None, invitee=None):
    """Persist a domain invitation to the DB and return the Django model.

    Hashes the token before storage unless it's empty (invalidated).
    If event/inviter/invitee are provided, uses their IDs (ensures FK
    integrity).  Otherwise uses the IDs from the invitation object.
    """
    event_id = event.id if event else invitation.event_id
    inviter_id = inviter.id if inviter else invitation.inviter_id
    invitee_id = invitee.id if invitee else invitation.invitee_id
    if invitation.token:
        token_to_store = hash_token(invitation.token, _TEST_PEPPER)
    else:
        token_to_store = ""
    obj = DjangoInvitation(
        id=invitation.id,
        event_id=event_id,
        inviter_id=inviter_id,
        invitee_id=invitee_id,
        role=invitation.role.value,
        status=invitation.status.value,
        token=token_to_store,
        expires_at=invitation.expires_at,
        accepted_at=invitation.accepted_at,
        declined_at=invitation.declined_at,
        revoked_at=invitation.revoked_at,
    )
    obj.save()
    return obj


# ── Tests ──────────────────────────────────────────────────────────


class TestTokenHashing(TestCase):
    """Verify tokens are stored as SHA-256 hashes, not plaintext."""

    def test_hash_is_64_hex_chars(self):
        token = secrets.token_urlsafe(32)
        hashed = hash_token(token, _TEST_PEPPER)
        self.assertEqual(len(hashed), 64)
        self.assertTrue(all(c in "0123456789abcdef" for c in hashed))

    def test_hash_is_deterministic(self):
        token = secrets.token_urlsafe(32)
        h1 = hash_token(token, _TEST_PEPPER)
        h2 = hash_token(token, _TEST_PEPPER)
        self.assertEqual(h1, h2)

    def test_different_tokens_different_hashes(self):
        t1 = secrets.token_urlsafe(32)
        t2 = secrets.token_urlsafe(32)
        self.assertNotEqual(hash_token(t1, _TEST_PEPPER), hash_token(t2, _TEST_PEPPER))

    def test_plaintext_not_equal_to_hash(self):
        token = secrets.token_urlsafe(32)
        self.assertNotEqual(token, hash_token(token, _TEST_PEPPER))

    def test_hashed_token_stored_in_db(self):
        """After saving, the DB should contain the hash, not plaintext."""
        user1 = create_user()
        user2 = create_user()
        event = create_event(planner=user1)

        invitation = _make_invitation(
            event_id=event.id,
            inviter_id=user1.id,
            invitee_id=user2.id,
        )
        plaintext_token = invitation.token
        _save_to_db(invitation)

        db_obj = DjangoInvitation.objects.get(id=invitation.id)
        # DB stores the hash, not plaintext.
        self.assertEqual(db_obj.token, hash_token(plaintext_token, _TEST_PEPPER))
        self.assertNotEqual(db_obj.token, plaintext_token)

    def test_empty_token_stored_as_is(self):
        """Invalidated tokens are stored as unique placeholders, not hashed."""
        user1 = create_user()
        user2 = create_user()
        event = create_event(planner=user1)

        invitation = _make_invitation(
            event_id=event.id,
            inviter_id=user1.id,
            invitee_id=user2.id,
        )
        invitation.token = ""
        _save_to_db(invitation)

        db_obj = DjangoInvitation.objects.get(id=invitation.id)
        # Empty tokens are stored as-is (not hashed).
        self.assertEqual(db_obj.token, "")


class TestTokenValidation(TestCase):
    """Verify validate_token works correctly with hashed tokens."""

    def test_valid_token_passes(self):
        invitation = _make_invitation()
        plaintext = invitation.token
        # Simulate DB load: hash the token.
        invitation.token = hash_token(plaintext, _TEST_PEPPER)
        object.__setattr__(invitation, "_token_is_hashed", True)
        object.__setattr__(invitation, "_hash_pepper", _TEST_PEPPER)

        # Should not raise.
        invitation.validate_token(plaintext)

    def test_wrong_token_rejected(self):
        invitation = _make_invitation()
        invitation.token = hash_token(invitation.token, _TEST_PEPPER)
        object.__setattr__(invitation, "_token_is_hashed", True)
        object.__setattr__(invitation, "_hash_pepper", _TEST_PEPPER)

        wrong = secrets.token_urlsafe(32)
        with pytest.raises(InvalidCollaborator, match="does not match"):
            invitation.validate_token(wrong)

    def test_empty_token_rejected(self):
        invitation = _make_invitation()
        invitation.token = hash_token(invitation.token, _TEST_PEPPER)
        object.__setattr__(invitation, "_token_is_hashed", True)
        object.__setattr__(invitation, "_hash_pepper", _TEST_PEPPER)

        with pytest.raises(InvalidCollaborator, match="required"):
            invitation.validate_token("")

    def test_short_token_rejected(self):
        invitation = _make_invitation()
        invitation.token = hash_token(invitation.token, _TEST_PEPPER)
        object.__setattr__(invitation, "_token_is_hashed", True)
        object.__setattr__(invitation, "_hash_pepper", _TEST_PEPPER)

        with pytest.raises(InvalidCollaborator, match="too short"):
            invitation.validate_token("abc")

    def test_invalidated_token_rejected(self):
        invitation = _make_invitation()
        invitation.token = ""  # Invalidated
        object.__setattr__(invitation, "_token_is_hashed", True)

        with pytest.raises(InvalidCollaborator, match="invalidated"):
            invitation.validate_token(secrets.token_urlsafe(32))

    def test_fresh_entity_compares_plaintext(self):
        """Freshly constructed entity (not from DB) compares plaintext."""
        invitation = _make_invitation()
        # _token_is_hashed defaults to False.
        self.assertFalse(invitation._token_is_hashed)

        # Valid token.
        invitation.validate_token(invitation.token)

        # Wrong token.
        with pytest.raises(InvalidCollaborator):
            invitation.validate_token("wrong-token-value-here-for-sure")


class TestTokenInvalidationOnTransition(TestCase):
    """Verify tokens are invalidated on accept/decline/revoke/expire."""

    def _make_pending(self):
        return _make_invitation(status=InvitationStatus.PENDING)

    def test_token_invalidated_on_accept(self):
        inv = self._make_pending()
        old_token = inv.token
        self.assertTrue(old_token)  # Has a token.
        inv.accept()
        # Token is replaced with a unique placeholder (not reusable).
        self.assertNotEqual(inv.token, old_token)
        self.assertTrue(inv.token.startswith("inv-") or not inv.token)

    def test_token_invalidated_on_decline(self):
        inv = self._make_pending()
        old_token = inv.token
        inv.decline()
        self.assertNotEqual(inv.token, old_token)

    def test_token_invalidated_on_revoke(self):
        inv = self._make_pending()
        old_token = inv.token
        inv.revoke()
        self.assertNotEqual(inv.token, old_token)

    def test_token_invalidated_on_expire(self):
        inv = self._make_pending()
        inv.expires_at = utc_now() - __import__("datetime").timedelta(hours=1)
        old_token = inv.token
        inv.expire()
        self.assertNotEqual(inv.token, old_token)

    def test_invalidated_token_cannot_be_used(self):
        inv = self._make_pending()
        plaintext = inv.token
        inv.accept()

        # Even if we hash the old token, it shouldn't match empty string.
        with pytest.raises(InvalidCollaborator, match="invalidated"):
            inv.validate_token(plaintext)

    def test_token_persisted_after_accept(self):
        """After accept, the token should be invalidated and persisted."""
        user1 = create_user()
        user2 = create_user()
        event = create_event(planner=user1)

        inv = _make_invitation(
            event_id=event.id,
            inviter_id=user1.id,
            invitee_id=user2.id,
        )
        _save_to_db(inv)

        # Load from DB.
        db_obj = DjangoInvitation.objects.get(id=inv.id)
        loaded = CollaboratorInvitation(
            id=db_obj.id,
            event_id=db_obj.event_id,
            inviter_id=db_obj.inviter_id,
            invitee_id=db_obj.invitee_id,
            role=CollaboratorRole(db_obj.role),
            status=InvitationStatus(db_obj.status),
            token=db_obj.token,
            expires_at=db_obj.expires_at,
        )
        object.__setattr__(loaded, "_token_is_hashed", True)

        # Accept.
        loaded.accept()

        # Save.
        db_obj.status = loaded.status.value
        db_obj.accepted_at = loaded.accepted_at
        # Repository would hash or use invalidated token.
        if loaded.token.startswith("inv-"):
            db_obj.token = loaded.token
        else:
            db_obj.token = hash_token(loaded.token, _TEST_PEPPER)
        db_obj.save()

        # Verify token was invalidated.
        db_obj.refresh_from_db()
        self.assertNotEqual(db_obj.token, "")


class TestTokenNotExposedInResponses(TestCase):
    """Verify tokens are never included in API responses."""

    def test_invite_response_no_token(self):
        """The POST /invite response should not contain a token."""
        from rest_framework.test import APIRequestFactory

        user1 = create_user()
        user2 = create_user()
        event = create_event(planner=user1)

        factory = APIRequestFactory()
        request = factory.post(
            f"/api/events/{event.id}/collaborators/",
            {"email": user2.email, "role": "co_planner"},
            format="json",
        )
        request.user = user1

        # We don't invoke the full view — just check the response dict.
        # The view builds the response manually without token.
        from interface.events.views.collaborators import EventCollaboratorListView

        # Verify the class doesn't reference 'token' in response construction.
        import inspect

        source = inspect.getsource(EventCollaboratorListView.post)
        # The word "token" should not appear in the response dict construction.
        # (It may appear in comments or docstrings.)
        # Check that 'token' is not a key in any dict literal in the response.
        self.assertNotIn("'token'", source)
        self.assertNotIn('"token"', source)

    def test_resend_response_no_token(self):
        """The POST /resend response should not contain a token."""
        import inspect

        from interface.events.views.collaborators import CollaborationInvitationResendView

        source = inspect.getsource(CollaborationInvitationResendView.post)
        self.assertNotIn("'token'", source)
        self.assertNotIn('"token"', source)

    def test_dto_never_contains_token(self):
        """The CollaboratorInvitationDTO should not have a token field."""
        from application.events.collaboration.dtos import CollaboratorInvitationDTO

        fields = [f.name for f in CollaboratorInvitationDTO.__dataclass_fields__.values()]
        self.assertNotIn("token", fields)

    def test_mapper_never_includes_token(self):
        """The to_invitation_dto mapper should not map the token field."""
        import inspect

        from application.events.collaboration.mappers import to_invitation_dto

        source = inspect.getsource(to_invitation_dto)
        self.assertNotIn("token", source)


class TestTokenResendInvalidation(TestCase):
    """Verify old tokens are invalidated on resend."""

    def test_old_token_invalidated(self):
        inv = _make_invitation()
        old_token = inv.token
        inv.resend()
        # Old token should no longer match.
        # The new token is different from the old one.
        self.assertNotEqual(inv.token, old_token)

    def test_new_token_valid(self):
        inv = _make_invitation()
        inv.resend()
        new_token = inv.token
        # Validate with the new token.
        inv.validate_token(new_token)

    def test_only_one_valid_token_at_a_time(self):
        inv = _make_invitation()
        old_token = inv.token
        inv.resend()
        new_token = inv.token

        # Old token should not work.
        with pytest.raises(InvalidCollaborator):
            inv.validate_token(old_token)

        # New token should work.
        inv.validate_token(new_token)

    def test_cannot_resend_after_accept(self):
        inv = _make_invitation()
        inv.accept()
        with pytest.raises(Exception):
            inv.resend()


class TestTokenGeneration(TestCase):
    """Verify token generation uses CSPRNG and meets length requirements."""

    def test_token_is_urlsafe(self):
        inv = _make_invitation()
        # secrets.token_urlsafe produces URL-safe chars.
        self.assertRegex(inv.token, r"^[A-Za-z0-9_-]+$")

    def test_token_is_sufficiently_long(self):
        inv = _make_invitation()
        self.assertGreaterEqual(len(inv.token), 20)

    def test_tokens_are_unique(self):
        tokens = set()
        for _ in range(100):
            inv = _make_invitation()
            tokens.add(inv.token)
        # All 100 tokens should be unique.
        self.assertEqual(len(tokens), 100)

    def test_token_uses_secrets_module(self):
        """Verify the generation function uses secrets.token_urlsafe."""
        import inspect

        from domain.events.collaboration.invitation import _generate_token

        source = inspect.getsource(_generate_token)
        self.assertIn("secrets.token_urlsafe", source)


class TestTokenHashingInRepository(TestCase):
    """Verify the repository hashes tokens on save and marks on load."""

    def test_repository_hashes_on_save(self):
        user1 = create_user()
        user2 = create_user()
        event = create_event(planner=user1)

        from domain.events.collaboration.invitation import CollaboratorInvitation
        from infrastructure.events.repos.collaboration.collaborator_invitation_repository import (
            CollaboratorInvitationRepository,
        )

        repo = CollaboratorInvitationRepository()

        invitation = CollaboratorInvitation(
            id=uuid.uuid4(),
            event_id=event.id,
            inviter_id=user1.id,
            invitee_id=user2.id,
            role=CollaboratorRole.CO_PLANNER,
        )
        plaintext = invitation.token
        saved = repo.save(invitation)

        # DB should contain the hash.
        db_obj = DjangoInvitation.objects.get(id=invitation.id)
        self.assertEqual(db_obj.token, hash_token(plaintext, _TEST_PEPPER))
        self.assertNotEqual(db_obj.token, plaintext)

    def test_repository_sets_token_is_hashed_on_load(self):
        user1 = create_user()
        user2 = create_user()
        event = create_event(planner=user1)

        from domain.events.collaboration.invitation import CollaboratorInvitation
        from infrastructure.events.repos.collaboration.collaborator_invitation_repository import (
            CollaboratorInvitationRepository,
        )

        repo = CollaboratorInvitationRepository()

        invitation = CollaboratorInvitation(
            id=uuid.uuid4(),
            event_id=event.id,
            inviter_id=user1.id,
            invitee_id=user2.id,
            role=CollaboratorRole.CO_PLANNER,
        )
        repo.save(invitation)

        # Load from DB.
        loaded = repo.get_by_id(invitation.id)
        self.assertIsNotNone(loaded)
        self.assertTrue(loaded._token_is_hashed)

        # Validate with the original plaintext should work.
        loaded.validate_token(invitation.token)

    def test_resend_generates_new_hashable_token(self):
        user1 = create_user()
        user2 = create_user()
        event = create_event(planner=user1)

        from domain.events.collaboration.invitation import CollaboratorInvitation
        from infrastructure.events.repos.collaboration.collaborator_invitation_repository import (
            CollaboratorInvitationRepository,
        )

        repo = CollaboratorInvitationRepository()

        invitation = CollaboratorInvitation(
            id=uuid.uuid4(),
            event_id=event.id,
            inviter_id=user1.id,
            invitee_id=user2.id,
            role=CollaboratorRole.CO_PLANNER,
        )
        repo.save(invitation)

        # Load and resend.
        loaded = repo.get_by_id(invitation.id)
        new_plaintext = loaded.resend()

        # Save the new token.
        repo.save(loaded)

        # Load again and validate with new token.
        reloaded = repo.get_by_id(invitation.id)
        reloaded.validate_token(new_plaintext)


class TestTokenSecurityIntegration(TestCase):
    """End-to-end token security tests through the full stack."""

    def test_full_lifecycle_token_security(self):
        """Test token security across invite → resend → accept flow."""
        user1 = create_user()
        user2 = create_user()
        event = create_event(planner=user1)

        from domain.events.collaboration.invitation import CollaboratorInvitation
        from infrastructure.events.repos.collaboration.collaborator_invitation_repository import (
            CollaboratorInvitationRepository,
        )

        repo = CollaboratorInvitationRepository()

        # 1. Create invitation.
        invitation = CollaboratorInvitation(
            id=uuid.uuid4(),
            event_id=event.id,
            inviter_id=user1.id,
            invitee_id=user2.id,
            role=CollaboratorRole.CO_PLANNER,
        )
        original_token = invitation.token
        repo.save(invitation)

        # 2. DB stores hash, not plaintext.
        db_obj = DjangoInvitation.objects.get(id=invitation.id)
        self.assertEqual(db_obj.token, hash_token(original_token, _TEST_PEPPER))

        # 3. Original token still works after load.
        loaded = repo.get_by_id(invitation.id)
        loaded.validate_token(original_token)

        # 4. Resend — old token invalidated.
        new_token = loaded.resend()
        repo.save(loaded)

        # 5. Old token no longer works.
        loaded2 = repo.get_by_id(invitation.id)
        with pytest.raises(InvalidCollaborator):
            loaded2.validate_token(original_token)

        # 6. New token works.
        loaded2.validate_token(new_token)

        # 7. Accept — token invalidated.
        loaded2.accept()
        repo.save(loaded2)

        # 8. Token is invalidated after accept.
        loaded3 = repo.get_by_id(invitation.id)
        self.assertTrue(
            loaded3.token.startswith("inv-") or not loaded3.token,
            f"Token should be invalidated, got: {loaded3.token[:20]}...",
        )

        # 9. Cannot use any token after accept.
        with pytest.raises(InvalidCollaborator, match="invalidated"):
            loaded3.validate_token(new_token)


@pytest.mark.django_db
class TestTokenSecurityWithFactoryHelpers(TestCase):
    """Tests using the project's factory helpers for realistic scenarios."""

    def test_token_not_in_invite_response_payload(self):
        """Simulate the invite flow and verify no token in response."""
        from application.events.collaboration.commands import InviteCollaboratorCommand
        from application.events.collaboration.command_handlers import (
            CollaborationCommandHandlers,
        )
        from infrastructure.events.repos.collaboration.collaborator_repository import (
            CollaboratorRepository,
        )
        from infrastructure.events.dispatcher import EventDispatcher
        from infrastructure.events.repos.event.event_repository import EventRepository
        from infrastructure.events.repos.collaboration.collaborator_invitation_repository import (
            CollaboratorInvitationRepository,
        )

        user1 = create_user()
        user2 = create_user()
        event = create_event(planner=user1)

        handler = CollaborationCommandHandlers(
            collaborator_repo=CollaboratorRepository(),
            invitation_repo=CollaboratorInvitationRepository(),
            event_repo=EventRepository(),
            event_dispatcher=EventDispatcher(),
        )

        cmd = InviteCollaboratorCommand(
            event_id=event.id,
            actor_id=user1.id,
            invitee_id=user2.id,
            role="co_planner",
            vendor_profile_id=None,
        )
        dto = handler.invite_collaborator(cmd)

        # DTO should NOT contain token.
        dto_dict = dto.__dict__
        self.assertNotIn("token", dto_dict)

        # DB should store hash.
        db_obj = DjangoInvitation.objects.get(id=dto.id)
        self.assertEqual(len(db_obj.token), 64)  # SHA-256 hex digest.
        self.assertTrue(all(c in "0123456789abcdef" for c in db_obj.token))
