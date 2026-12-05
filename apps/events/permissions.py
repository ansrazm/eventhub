from rest_framework import permissions


class IsOrganizerOrReadOnly(permissions.BasePermission):
    """Anyone may read; only organizers (or staff) may write."""

    message = "Only organizers can modify this resource."

    def has_permission(self, request, view):
        if request.method in permissions.SAFE_METHODS:
            return True
        user = request.user
        return bool(user and user.is_authenticated and user.is_organizer)


class IsEventOwnerOrReadOnly(IsOrganizerOrReadOnly):
    """Object-level: only the owning organizer (or staff) may modify.

    Works for Event itself and for objects that hang off an event (Track, Session).
    """

    message = "You can only modify resources that belong to your own events."

    def has_object_permission(self, request, view, obj):
        if request.method in permissions.SAFE_METHODS:
            return True
        event = getattr(obj, "event", obj)
        return request.user.is_staff or event.organizer_id == request.user.id
