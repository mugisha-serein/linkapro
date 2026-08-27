from rest_framework.permissions import BasePermission


class IsPlanner(BasePermission):
    message = "Planner access required."

    def has_permission(self, request, view):
        user = getattr(request, "user", None)
        return bool(
            user and user.is_authenticated and getattr(user, "role", None) == "planner"
        )


class IsVendor(BasePermission):
    message = "Vendor access required."

    def has_permission(self, request, view):
        user = getattr(request, "user", None)
        return bool(
            user and user.is_authenticated and getattr(user, "role", None) == "vendor"
        )


class IsAdmin(BasePermission):
    message = "Admin access required."

    def has_permission(self, request, view):
        user = getattr(request, "user", None)
        return bool(
            user and user.is_authenticated and getattr(user, "role", None) == "admin"
        )


class IsEventOwner(BasePermission):
    """Verify the authenticated user owns or collaborates on the event.

    Resolves the event from ``event_id`` in the URL kwargs, attaches it to
    ``request.event``, and returns ``True`` when the user is:

    * The event planner (owner), **or**
    * A collaborator with ``co_planner`` or ``vendor`` role.

    For ``vendor`` collaborators the permission is granted but the
    view may further restrict write operations.

    When the event does not exist or the user is not authorized, a 404
    is raised (via ``Http404``) instead of 403, to avoid leaking the
    existence of events the caller is not authorized to see.

    For views whose URL contains a sub-resource ID instead of ``event_id``
    (checklist items, budget lines, guests, timeline blocks), use the
    companion permission classes :class:`IsChecklistItemOwner`,
    :class:`IsBudgetLineOwner`, etc.
    """

    message = "You do not have access to this event."

    # When True, write requests (POST/PUT/PATCH/DELETE) are rejected for
    # events in a terminal status (archived, cancelled).
    enforce_writable = True

    def has_permission(self, request, view):
        from django.http import Http404

        user = getattr(request, "user", None)
        if not user or not user.is_authenticated:
            return False

        event_id = view.kwargs.get("event_id")
        if event_id is None:
            # No event_id in URL — sub-resource views must resolve the
            # event themselves and attach it to request.event before the
            # permission layer runs (e.g. via a custom dispatch).
            if not hasattr(request, "event") or request.event is None:
                raise Http404
            return True

        event = self._fetch_event(event_id)
        if event is None:
            raise Http404

        # Owner check
        if str(event.planner_id) == str(user.id):
            request.event = event
            request.event_role = "owner"
            self._check_writable(request, event)
            return True

        # Collaboration check
        if self._is_collaborator(event.id, user.id):
            request.event = event
            collab = self._get_collaborator(event.id, user.id)
            request.event_role = collab.role if collab else "co_planner"
            self._check_writable(request, event)
            return True

        raise Http404

    def _check_writable(self, request, event):
        """Raise PermissionDenied if the event is terminal and the request is a write."""
        if not self.enforce_writable:
            return
        if request.method in ("GET", "HEAD", "OPTIONS"):
            return
        terminal = {"archived", "cancelled"}
        if event.status in terminal:
            from rest_framework.exceptions import PermissionDenied

            raise PermissionDenied(f"Event is '{event.status}' and cannot be modified.")

    @staticmethod
    def _fetch_event(event_id):
        from interface.events.models import Event

        try:
            return Event.objects.get(id=event_id)
        except Event.DoesNotExist:
            return None

    @staticmethod
    def _is_collaborator(event_id, user_id):
        from interface.events.models import EventCollaborator

        # Only ACTIVE collaborators grant access.
        # Removed/soft-deleted collaborators get NO access.
        return EventCollaborator.objects.filter(
            event_id=event_id, user_id=user_id, is_active=True
        ).exists()

    @staticmethod
    def _get_collaborator(event_id, user_id):
        from interface.events.models import EventCollaborator

        return EventCollaborator.objects.filter(
            event_id=event_id, user_id=user_id, is_active=True
        ).first()


class IsChecklistItemOwner(BasePermission):
    """Resolve the event from a checklist item and verify ownership.

    URL pattern must contain ``checklist_id`` or ``item_id``. The resolved
    event is attached to ``request.event`` for downstream use.
    """

    message = "You do not have access to this event."

    def has_permission(self, request, view):
        from django.http import Http404

        user = getattr(request, "user", None)
        if not user or not user.is_authenticated:
            return False

        from interface.events.models import Checklist, ChecklistItem

        checklist_id = view.kwargs.get("checklist_id")
        if checklist_id:
            event_id = (
                Checklist.objects.filter(id=checklist_id)
                .values_list("event_id", flat=True)
                .first()
            )
        else:
            item_id = view.kwargs.get("item_id")
            if not item_id:
                raise Http404
            event_id = (
                ChecklistItem.objects.filter(id=item_id)
                .values_list("checklist__event_id", flat=True)
                .first()
            )

        if event_id is None:
            raise Http404

        return _attach_and_verify_event(request, event_id, user)


class IsSubResourceOwner(BasePermission):
    """Resolve the event from a sub-resource and verify ownership.

    Subclass this and set ``resource_model`` and ``event_lookup`` on the
    view or pass them as class attributes. ``event_lookup`` is the
    ORM field path from the resource to the event FK (e.g.
    ``"event_id"`` or ``"checklist__event_id"``).
    """

    message = "You do not have access to this event."
    resource_model = None
    event_lookup = "event_id"
    id_kwarg = None  # set in subclass, e.g. "line_id"

    def has_permission(self, request, view):
        from django.http import Http404

        user = getattr(request, "user", None)
        if not user or not user.is_authenticated:
            return False

        resource_id = view.kwargs.get(self.id_kwarg) if self.id_kwarg else None
        if not resource_id or not self.resource_model:
            raise Http404

        event_id = (
            self.resource_model.objects.filter(id=resource_id)
            .values_list(self.event_lookup, flat=True)
            .first()
        )
        if event_id is None:
            raise Http404

        return _attach_and_verify_event(request, event_id, user)


class IsBudgetLineOwner(IsSubResourceOwner):
    message = "You do not have access to this event."
    id_kwarg = "line_id"
    event_lookup = "event_id"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        from interface.events.models import BudgetLine as M

        self.__class__.resource_model = M


class IsGuestOwner(IsSubResourceOwner):
    message = "You do not have access to this event."
    id_kwarg = "guest_id"
    event_lookup = "event_id"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        from interface.events.models import GuestEntry as M

        self.__class__.resource_model = M


class IsTimelineBlockOwner(IsSubResourceOwner):
    message = "You do not have access to this event."
    id_kwarg = "block_id"
    event_lookup = "event_id"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        from interface.events.models import TimelineBlock as M

        self.__class__.resource_model = M


def _attach_and_verify_event(request, event_id, user):
    """Fetch the event, attach to ``request.event``, check ownership.

    Grants access if the user is the event planner (owner) **or** an
    active collaborator.  Raises ``Http404`` when the event does not
    exist or the user is not authorized, to avoid leaking event
    existence.
    """
    from django.http import Http404

    from interface.events.models import Event, EventCollaborator

    event = Event.objects.filter(id=event_id).first()
    if event is None:
        raise Http404

    # Owner check
    if str(event.planner_id) == str(user.id):
        request.event = event
        request.event_role = "owner"
        return True

    # Collaborator check — only ACTIVE collaborators grant access.
    # Removed/soft-deleted collaborators get NO access.
    if EventCollaborator.objects.filter(
        event_id=event_id, user_id=user.id, is_active=True
    ).exists():
        request.event = event
        collab = EventCollaborator.objects.filter(
            event_id=event_id, user_id=user.id, is_active=True
        ).first()
        request.event_role = collab.role if collab else "co_planner"
        return True

    raise Http404


def _verify_event_matches_resource(request, event_id_from_url, resource_event_id):
    """Verify that a sub-resource belongs to the event in the URL.

    Prevents event UUID swapping: changing the event_id in the URL
    to access a resource that belongs to a different event.

    Raises ``Http404`` if the resource does not belong to the
    specified event.
    """
    from django.http import Http404

    if str(event_id_from_url) != str(resource_event_id):
        raise Http404


class IsEventCollaborator(BasePermission):
    """Verify the user can READ the event (owner or any active collaborator).

    This is a READ-ONLY permission.  Write operations must use
    ``CanWriteEvent`` instead.

    Interface permissions are early protection — the application
    authorization layer is authoritative and must always run.
    This permission must NEVER grant more authority than the
    application policy.
    """

    message = "You do not have access to this event."

    def has_permission(self, request, view):
        from django.http import Http404

        user = getattr(request, "user", None)
        if not user or not user.is_authenticated:
            return False

        event_id = view.kwargs.get("event_id")
        if event_id is None:
            if not hasattr(request, "event") or request.event is None:
                raise Http404
            return True

        event = IsEventOwner._fetch_event(event_id)
        if event is None:
            raise Http404

        # Owner check
        if str(event.planner_id) == str(user.id):
            request.event = event
            request.event_role = "owner"
            return True

        # Collaborator check — only ACTIVE collaborators grant access.
        if IsEventOwner._is_collaborator(event.id, user.id):
            request.event = event
            collab = IsEventOwner._get_collaborator(event.id, user.id)
            request.event_role = collab.role if collab else "co_planner"
            return True

        raise Http404


class CanWriteEvent(BasePermission):
    """Verify the user can WRITE to the event (owner or co_planner only).

    Vendors are DENIED — they have read-only access via the vendor portal.

    This is the interface-level write gate.  The application authorization
    layer (require_capability) is authoritative and must always run.
    This permission must NEVER grant more authority than the application
    policy.
    """

    message = "You do not have permission to modify this event."
    enforce_writable = True

    def has_permission(self, request, view):
        from django.http import Http404

        user = getattr(request, "user", None)
        if not user or not user.is_authenticated:
            return False

        event_id = view.kwargs.get("event_id")
        if event_id is None:
            if not hasattr(request, "event") or request.event is None:
                raise Http404
            # If event is already attached, check role.
            event_role = getattr(request, "event_role", None)
            if event_role == "owner":
                return True
            if event_role in ("co_planner",):
                return True
            # Vendor or unknown role → denied for writes.
            return False

        event = IsEventOwner._fetch_event(event_id)
        if event is None:
            raise Http404

        # Owner check — owner can always write.
        if str(event.planner_id) == str(user.id):
            request.event = event
            request.event_role = "owner"
            self._check_writable(request, event)
            return True

        # Collaborator check — only co_planner can write.
        if IsEventOwner._is_collaborator(event.id, user.id):
            collab = IsEventOwner._get_collaborator(event.id, user.id)
            if collab and collab.role == "co_planner":
                request.event = event
                request.event_role = collab.role
                self._check_writable(request, event)
                return True
            # Vendor collaborators → denied for writes.
            raise Http404

        raise Http404

    def _check_writable(self, request, event):
        """Raise PermissionDenied if the event is terminal and the request is a write."""
        if not self.enforce_writable:
            return
        if request.method in ("GET", "HEAD", "OPTIONS"):
            return
        terminal = {"archived", "cancelled"}
        if event.status in terminal:
            from rest_framework.exceptions import PermissionDenied

            raise PermissionDenied(f"Event is '{event.status}' and cannot be modified.")
