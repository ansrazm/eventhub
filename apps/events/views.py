from django.db.models import Q
from rest_framework import viewsets

from .filters import EventFilter, TrackFilter
from .models import Event, Speaker, Track
from .permissions import IsEventOwnerOrReadOnly, IsOrganizerOrReadOnly
from .serializers import EventSerializer, SpeakerSerializer, TrackSerializer


def visible_events(user):
    """Published events for everyone; drafts/cancelled only for their owner (or staff)."""
    qs = Event.objects.all()
    if user.is_authenticated and user.is_staff:
        return qs
    public = Q(status=Event.Status.PUBLISHED)
    if user.is_authenticated:
        return qs.filter(public | Q(organizer=user))
    return qs.filter(public)


class EventViewSet(viewsets.ModelViewSet):
    serializer_class = EventSerializer
    permission_classes = (IsEventOwnerOrReadOnly,)
    filterset_class = EventFilter
    search_fields = ("title", "description", "venue_name", "city")
    ordering_fields = ("start_time", "capacity", "created_at")

    def get_queryset(self):
        return visible_events(self.request.user).select_related("organizer")

    def perform_create(self, serializer):
        serializer.save(organizer=self.request.user)


class TrackViewSet(viewsets.ModelViewSet):
    serializer_class = TrackSerializer
    permission_classes = (IsEventOwnerOrReadOnly,)
    filterset_class = TrackFilter
    search_fields = ("name", "description", "room")
    ordering_fields = ("name",)

    def get_queryset(self):
        events = visible_events(self.request.user)
        return Track.objects.filter(event__in=events).select_related("event")


class SpeakerViewSet(viewsets.ModelViewSet):
    queryset = Speaker.objects.all()
    serializer_class = SpeakerSerializer
    permission_classes = (IsOrganizerOrReadOnly,)
    search_fields = ("name", "email", "company")
    ordering_fields = ("name",)
