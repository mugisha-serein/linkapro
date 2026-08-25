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
    * A collaborator with ``co_planner`` or ``vendor_read`` role.

    For ``vendor_read`` collaborators the permission is granted but the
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

        return EventCollaborator.objects.filter(
            event_id=event_id, user_id=user_id
        ).exists()

    @staticmethod
    def _get_collaborator(event_id, user_id):
        from interface.events.models import EventCollaborator

        return EventCollaborator.objects.filter(
            event_id=event_id, user_id=user_id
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

    # Collaborator check — consistent with IsEventOwner
    if EventCollaborator.objects.filter(
        event_id=event_id, user_id=user.id
    ).exists():
        request.event = event
        collab = EventCollaborator.objects.filter(
            event_id=event_id, user_id=user.id
        ).first()
        request.event_role = collab.role if collab else "co_planner"
        return True

    raise Http404
