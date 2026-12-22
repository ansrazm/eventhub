import logging

from django.conf import settings
from rest_framework import serializers

from .exceptions import ScheduleConflict
from .models import Event, Session, Speaker, Track
from .services import find_speaker_conflicts, find_track_conflict, sessions_outside_window

logger = logging.getLogger(__name__)


class EventSerializer(serializers.ModelSerializer):
    organizer = serializers.PrimaryKeyRelatedField(read_only=True)
    registered_count = serializers.SerializerMethodField()
    available_seats = serializers.SerializerMethodField()

    class Meta:
        model = Event
        fields = (
            "id", "title", "description", "venue_name", "venue_address", "city",
            "latitude", "longitude", "cover",
            "capacity", "registered_count", "available_seats",
            "start_time", "end_time", "status", "organizer",
            "created_at", "updated_at",
        )
        read_only_fields = ("id", "organizer", "created_at", "updated_at")
        extra_kwargs = {"capacity": {"min_value": 1}}

    def get_fields(self):
        fields = super().get_fields()
        if not settings.COVER_UPLOADS:
            fields["cover"].read_only = True
        return fields

    def _confirmed(self, obj):
        # `registered_count` is annotated by the view (no N+1); fall back to a query
        # for objects that did not come from the annotated queryset (e.g. after create).
        count = getattr(obj, "registered_count", None)
        if count is None:
            count = obj.registrations.filter(status="confirmed").count()
        return count

    def get_registered_count(self, obj) -> int:
        return self._confirmed(obj)

    def get_available_seats(self, obj) -> int:
        return max(obj.capacity - self._confirmed(obj), 0)

    def validate_capacity(self, value):
        if self.instance:
            confirmed = self.instance.registrations.filter(status="confirmed").count()
            if value < confirmed:
                raise serializers.ValidationError(
                    f"Capacity cannot be lower than the {confirmed} confirmed registrations."
                )
        return value

    def validate(self, attrs):
        start = attrs.get("start_time", getattr(self.instance, "start_time", None))
        end = attrs.get("end_time", getattr(self.instance, "end_time", None))
        if start and end and end <= start:
            raise serializers.ValidationError({"end_time": "End time must be after start time."})
        latitude = attrs.get("latitude", getattr(self.instance, "latitude", None))
        longitude = attrs.get("longitude", getattr(self.instance, "longitude", None))
        if (latitude is None) != (longitude is None):
            missing = "latitude" if latitude is None else "longitude"
            raise serializers.ValidationError({missing: "Set both latitude and longitude, or neither."})
        if self.instance and start and end:
            stray = sessions_outside_window(self.instance, start, end).first()
            if stray:
                raise serializers.ValidationError(
                    {"start_time": f"Cannot change the event dates: session '{stray.title}' would fall outside them."}
                )
        return attrs


class SpeakerSerializer(serializers.ModelSerializer):
    class Meta:
        model = Speaker
        fields = ("id", "name", "email", "bio", "company", "created_at")
        read_only_fields = ("id", "created_at")


class TrackSerializer(serializers.ModelSerializer):
    class Meta:
        model = Track
        fields = ("id", "event", "name", "description", "room")
        read_only_fields = ("id",)

    def validate_event(self, event):
        # Only the event's owner (or staff) may attach tracks to it.
        user = self.context["request"].user
        if not (user.is_staff or event.organizer_id == user.id):
            raise serializers.ValidationError("You can only add tracks to your own events.")
        return event

    def validate(self, attrs):
        # A track cannot be moved to another event once created.
        if self.instance and "event" in attrs and attrs["event"] != self.instance.event:
            raise serializers.ValidationError({"event": "A track cannot be moved to another event."})
        event = attrs.get("event", getattr(self.instance, "event", None))
        name = attrs.get("name", getattr(self.instance, "name", None))
        clash = Track.objects.filter(event=event, name__iexact=name)
        if self.instance:
            clash = clash.exclude(pk=self.instance.pk)
        if clash.exists():
            raise serializers.ValidationError({"name": "This event already has a track with that name."})
        return attrs


def _fmt(session):
    return f"'{session.title}' ({session.start_time:%Y-%m-%d %H:%M}-{session.end_time:%H:%M} UTC)"


class SessionSerializer(serializers.ModelSerializer):
    speakers = serializers.PrimaryKeyRelatedField(
        many=True, queryset=Speaker.objects.all(), required=False
    )
    speakers_detail = SpeakerSerializer(source="speakers", many=True, read_only=True)

    class Meta:
        model = Session
        fields = (
            "id", "event", "track", "title", "description", "start_time", "end_time",
            "speakers", "speakers_detail", "created_at", "updated_at",
        )
        read_only_fields = ("id", "created_at", "updated_at")

    def validate_event(self, event):
        user = self.context["request"].user
        if not (user.is_staff or event.organizer_id == user.id):
            raise serializers.ValidationError("You can only schedule sessions in your own events.")
        if event.status == Event.Status.CANCELLED:
            raise serializers.ValidationError("Cannot schedule sessions in a cancelled event.")
        return event

    def validate(self, attrs):
        inst = self.instance
        event = attrs.get("event", getattr(inst, "event", None))
        track = attrs.get("track", getattr(inst, "track", None))
        start = attrs.get("start_time", getattr(inst, "start_time", None))
        end = attrs.get("end_time", getattr(inst, "end_time", None))
        speakers = attrs.get("speakers", list(inst.speakers.all()) if inst else [])

        # --- 400: malformed / inconsistent input ---
        if inst and "event" in attrs and attrs["event"] != inst.event:
            raise serializers.ValidationError({"event": "A session cannot be moved to another event."})
        if track.event_id != event.pk:
            raise serializers.ValidationError({"track": "Track does not belong to this event."})
        if end <= start:
            raise serializers.ValidationError({"end_time": "End time must be after start time."})
        if start < event.start_time or end > event.end_time:
            raise serializers.ValidationError(
                {"start_time": "Session must fall within the event's start and end time."}
            )

        # --- 409: clashes with the existing schedule ---
        exclude_pk = inst.pk if inst else None
        clash = find_track_conflict(track, start, end, exclude_pk)
        if clash:
            logger.warning("track conflict track=%s new=[%s,%s] existing_session=%s", track.pk, start, end, clash.pk)
            raise ScheduleConflict({"track": f"Overlaps with session {_fmt(clash)} in track '{track.name}'."})

        speaker_clashes = find_speaker_conflicts(speakers, start, end, exclude_pk)
        if speaker_clashes:
            logger.warning("speaker conflict speakers=%s new=[%s,%s]", [sp.pk for sp in speaker_clashes], start, end)
            raise ScheduleConflict(
                {
                    "speakers": [
                        f"{sp.name} is already booked in {_fmt(sess)}."
                        for sp, sess in speaker_clashes.items()
                    ]
                }
            )
        return attrs
