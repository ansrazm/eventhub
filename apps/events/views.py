from django.db import IntegrityError, transaction
from django.db.models import Count, Q
from rest_framework import viewsets

from .exceptions import ScheduleConflict
from .filters import EventFilter, SessionFilter, TrackFilter
from .locking import lock_speakers, lock_tracks
from .models import Event, Session, Speaker, Track
from .permissions import IsEventOwnerOrReadOnly, IsOrganizerOrReadOnly
from .serializers import EventSerializer, SessionSerializer, SpeakerSerializer, TrackSerializer
from .services import find_speaker_conflicts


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
    # Explicit: annotate(Count) drops Meta.ordering, which would make pagination unstable.
    ordering = ("start_time", "id")

    def get_queryset(self):
        return (
            visible_events(self.request.user)
            .select_related("organizer")
            .annotate(
                registered_count=Count("registrations", filter=Q(registrations__status="confirmed"))
            )
        )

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


class SessionViewSet(viewsets.ModelViewSet):
    serializer_class = SessionSerializer
    permission_classes = (IsEventOwnerOrReadOnly,)
    filterset_class = SessionFilter
    search_fields = ("title", "description", "speakers__name")
    ordering_fields = ("start_time", "title")

    def get_queryset(self):
        events = visible_events(self.request.user)
        return (
            Session.objects.filter(event__in=events)
            .select_related("event", "track")
            .prefetch_related("speakers")
        )

    def _save(self, serializer):
        # Serializer validation catches conflicts early; the ExclusionConstraint is the
        # safety net for two concurrent requests racing for the same slot.
        track = serializer.validated_data.get("track")
        instance = serializer.instance
        previous = instance.track_id if instance else None
        data = serializer.validated_data
        speakers = data["speakers"] if "speakers" in data else list(instance.speakers.all()) if instance else []
        start = data.get("start_time") or instance.start_time
        end = data.get("end_time") or instance.end_time
        try:
            with transaction.atomic():
                # Serialize writers per track so a race ends in a 409, never a deadlock 500.
                lock_tracks([previous, track.pk if track else None])
                lock_speakers(speakers)
                # Re-check under the lock: another request may have booked a speaker since validation.
                if find_speaker_conflicts(speakers, start, end, instance.pk if instance else None):
                    raise ScheduleConflict({"speakers": ["A speaker was just booked in this slot."]})
                serializer.save()
        except IntegrityError as exc:
            if "no_overlapping_sessions_in_track" in str(exc):
                raise ScheduleConflict({"track": "Another session was just booked in this slot."}) from exc
            raise

    def perform_create(self, serializer):
        self._save(serializer)

    def perform_update(self, serializer):
        self._save(serializer)
