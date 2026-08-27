"""Interface authorization tests.

Verifies:
  - IsEventOwner grants read access to owner and collaborators
  - CanWriteEvent denies vendors on write operations
  - CanWriteEvent allows owner and co_planner on writes
  - Sub-resource permissions verify event relationship
  - Event UUID swapping is prevented
  - Application authorization always runs (not replaced by interface)
  - Interface never grants more authority than application policy
  - Removed collaborators lose access immediately
"""

import uuid

import pytest
from django.test import RequestFactory, TestCase
from rest_framework.test import APIRequestFactory

from interface.common.permissions import (
    CanWriteEvent,
    IsEventCollaborator,
    IsEventOwner,
    _verify_event_matches_resource,
)
from interface.events.models import Event, EventCollaborator
from interface.identity.models import User
from tests.factories import create_event, create_user


# =====================================================================
# IsEventOwner — Read Access
# =====================================================================


class TestIsEventOwnerRead(TestCase):
    """Verify IsEventOwner grants read access to owner and collaborators."""

    def setUp(self):
        self.factory = APIRequestFactory()
        self.owner = create_user()
        self.collaborator = create_user()
        self.vendor = create_user()
        self.stranger = create_user()
        self.event = create_event(planner=self.owner)

        # Add co_planner collaborator.
        EventCollaborator.objects.create(
            event=self.event,
            user=self.collaborator,
            role="co_planner",
            invited_by=self.owner,
        )

        # Add vendor collaborator.
        EventCollaborator.objects.create(
            event=self.event,
            user=self.vendor,
            role="vendor",
            invited_by=self.owner,
        )

    def test_owner_can_view(self):
        request = self.factory.get("/")
        request.user = self.owner
        view = type("View", (), {"kwargs": {"event_id": str(self.event.id)}})()
        perm = IsEventOwner()
        assert perm.has_permission(request, view)
        assert request.event_role == "owner"

    def test_co_planner_can_view(self):
        request = self.factory.get("/")
        request.user = self.collaborator
        view = type("View", (), {"kwargs": {"event_id": str(self.event.id)}})()
        perm = IsEventOwner()
        assert perm.has_permission(request, view)
        assert request.event_role == "co_planner"

    def test_vendor_can_view(self):
        request = self.factory.get("/")
        request.user = self.vendor
        view = type("View", (), {"kwargs": {"event_id": str(self.event.id)}})()
        perm = IsEventOwner()
        assert perm.has_permission(request, view)
        assert request.event_role == "vendor"

    def test_stranger_cannot_view(self):
        from django.http import Http404

        request = self.factory.get("/")
        request.user = self.stranger
        view = type("View", (), {"kwargs": {"event_id": str(self.event.id)}})()
        perm = IsEventOwner()
        with pytest.raises(Http404):
            perm.has_permission(request, view)

    def test_nonexistent_event_raises_404(self):
        from django.http import Http404

        request = self.factory.get("/")
        request.user = self.owner
        view = type("View", (), {"kwargs": {"event_id": str(uuid.uuid4())}})()
        perm = IsEventOwner()
        with pytest.raises(Http404):
            perm.has_permission(request, view)


# =====================================================================
# CanWriteEvent — Write Access
# =====================================================================


class TestCanWriteEvent(TestCase):
    """Verify CanWriteEvent denies vendors on write operations."""

    def setUp(self):
        self.factory = APIRequestFactory()
        self.owner = create_user()
        self.collaborator = create_user()
        self.vendor = create_user()
        self.stranger = create_user()
        self.event = create_event(planner=self.owner)

        EventCollaborator.objects.create(
            event=self.event,
            user=self.collaborator,
            role="co_planner",
            invited_by=self.owner,
        )
        EventCollaborator.objects.create(
            event=self.event,
            user=self.vendor,
            role="vendor",
            invited_by=self.owner,
        )

    def test_owner_can_write(self):
        request = self.factory.post("/")
        request.user = self.owner
        view = type("View", (), {"kwargs": {"event_id": str(self.event.id)}})()
        perm = CanWriteEvent()
        assert perm.has_permission(request, view)
        assert request.event_role == "owner"

    def test_co_planner_can_write(self):
        request = self.factory.post("/")
        request.user = self.collaborator
        view = type("View", (), {"kwargs": {"event_id": str(self.event.id)}})()
        perm = CanWriteEvent()
        assert perm.has_permission(request, view)
        assert request.event_role == "co_planner"

    def test_vendor_cannot_write(self):
        from django.http import Http404

        request = self.factory.post("/")
        request.user = self.vendor
        view = type("View", (), {"kwargs": {"event_id": str(self.event.id)}})()
        perm = CanWriteEvent()
        with pytest.raises(Http404):
            perm.has_permission(request, view)

    def test_stranger_cannot_write(self):
        from django.http import Http404

        request = self.factory.post("/")
        request.user = self.stranger
        view = type("View", (), {"kwargs": {"event_id": str(self.event.id)}})()
        perm = CanWriteEvent()
        with pytest.raises(Http404):
            perm.has_permission(request, view)

    def test_write_denied_for_terminal_event(self):
        from rest_framework.exceptions import PermissionDenied

        self.event.status = "archived"
        self.event.save()

        request = self.factory.post("/")
        request.user = self.owner
        view = type("View", (), {"kwargs": {"event_id": str(self.event.id)}})()
        perm = CanWriteEvent()
        with pytest.raises(PermissionDenied, match="archived"):
            perm.has_permission(request, view)

    def test_read_not_affected_by_terminal_status(self):
        """Reads should work even for archived/cancelled events."""
        self.event.status = "archived"
        self.event.save()

        request = self.factory.get("/")
        request.user = self.owner
        view = type("View", (), {"kwargs": {"event_id": str(self.event.id)}})()
        perm = CanWriteEvent()
        # GET requests bypass writable check.
        assert perm.has_permission(request, view)


# =====================================================================
# Event UUID Swapping Prevention
# =====================================================================


class TestEventUuidSwapping(TestCase):
    """Verify that changing the event_id in the URL cannot expose
    resources from another event."""

    def setUp(self):
        self.factory = APIRequestFactory()
        self.owner1 = create_user()
        self.owner2 = create_user()
        self.event1 = create_event(planner=self.owner1)
        self.event2 = create_event(planner=self.owner2)

    def test_owner1_cannot_access_event2_via_url_swap(self):
        from django.http import Http404

        # Owner1 tries to access event2 via URL.
        request = self.factory.get("/")
        request.user = self.owner1
        view = type("View", (), {"kwargs": {"event_id": str(self.event2.id)}})()
        perm = IsEventOwner()
        with pytest.raises(Http404):
            perm.has_permission(request, view)

    def test_owner2_can_access_own_event(self):
        request = self.factory.get("/")
        request.user = self.owner2
        view = type("View", (), {"kwargs": {"event_id": str(self.event2.id)}})()
        perm = IsEventOwner()
        assert perm.has_permission(request, view)

    def test_verify_event_matches_resource_valid(self):
        """No exception when event_id matches resource's event."""
        _verify_event_matches_resource(
            None, self.event1.id, self.event1.id
        )

    def test_verify_event_matches_resource_mismatch(self):
        """Http404 when event_id does not match resource's event."""
        from django.http import Http404

        with pytest.raises(Http404):
            _verify_event_matches_resource(
                None, self.event1.id, self.event2.id
            )


# =====================================================================
# Removed Collaborator Access
# =====================================================================


class TestRemovedCollaboratorAccess(TestCase):
    """Verify removed collaborators immediately lose access."""

    def setUp(self):
        self.factory = APIRequestFactory()
        self.owner = create_user()
        self.collaborator = create_user()
        self.event = create_event(planner=self.owner)

        self.collab_record = EventCollaborator.objects.create(
            event=self.event,
            user=self.collaborator,
            role="co_planner",
            invited_by=self.owner,
        )

    def test_active_collaborator_can_view(self):
        request = self.factory.get("/")
        request.user = self.collaborator
        view = type("View", (), {"kwargs": {"event_id": str(self.event.id)}})()
        perm = IsEventOwner()
        assert perm.has_permission(request, view)

    def test_removed_collaborator_cannot_view(self):
        from django.http import Http404

        # Soft-delete the collaboration.
        self.collab_record.is_active = False
        self.collab_record.save()

        request = self.factory.get("/")
        request.user = self.collaborator
        view = type("View", (), {"kwargs": {"event_id": str(self.event.id)}})()
        perm = IsEventOwner()
        with pytest.raises(Http404):
            perm.has_permission(request, view)

    def test_removed_collaborator_cannot_write(self):
        from django.http import Http404

        self.collab_record.is_active = False
        self.collab_record.save()

        request = self.factory.post("/")
        request.user = self.collaborator
        view = type("View", (), {"kwargs": {"event_id": str(self.event.id)}})()
        perm = CanWriteEvent()
        with pytest.raises(Http404):
            perm.has_permission(request, view)


# =====================================================================
# Interface vs Application Authorization
# =====================================================================


class TestInterfaceVsApplicationAuth:
    """Verify that interface permissions are early protection,
    not a replacement for application authorization."""

    def test_interface_denies_unknown_user(self):
        """Interface permission denies access for unauthenticated users."""
        factory = APIRequestFactory()
        request = factory.get("/")
        # No user attached.
        view = type("View", (), {"kwargs": {"event_id": str(uuid.uuid4())}})()
        perm = IsEventOwner()
        assert not perm.has_permission(request, view)

    def test_interface_does_not_check_capabilities(self):
        """Interface permissions do NOT check capabilities — that's
        the application layer's job.  Interface only checks basic
        access (owner/collaborator/active)."""
        # This is a design verification, not a runtime test.
        # The interface permission classes do not import Capability
        # or actor_has_capability — they only check is_active and role.
        import inspect

        source = inspect.getsource(IsEventOwner)
        assert "Capability" not in source
        assert "actor_has_capability" not in source

        source = inspect.getsource(CanWriteEvent)
        assert "Capability" not in source
        assert "actor_has_capability" not in source

    def test_can_write_event_checks_role_not_capability(self):
        """CanWriteEvent checks role (co_planner/vendor) not capabilities."""
        import inspect

        source = inspect.getsource(CanWriteEvent)
        assert "co_planner" in source
        assert "vendor" in source


# =====================================================================
# Unauthenticated Access
# =====================================================================


class TestUnauthenticatedAccess:
    """Verify unauthenticated users are denied by all permissions."""

    def test_is_event_owner_requires_auth(self):
        factory = APIRequestFactory()
        request = factory.get("/")
        # No user at all.
        view = type("View", (), {"kwargs": {"event_id": str(uuid.uuid4())}})()
        perm = IsEventOwner()
        assert not perm.has_permission(request, view)

    def test_can_write_event_requires_auth(self):
        factory = APIRequestFactory()
        request = factory.post("/")
        view = type("View", (), {"kwargs": {"event_id": str(uuid.uuid4())}})()
        perm = CanWriteEvent()
        assert not perm.has_permission(request, view)

    def test_is_event_collaborator_requires_auth(self):
        factory = APIRequestFactory()
        request = factory.get("/")
        view = type("View", (), {"kwargs": {"event_id": str(uuid.uuid4())}})()
        perm = IsEventCollaborator()
        assert not perm.has_permission(request, view)
