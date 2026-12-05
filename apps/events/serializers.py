from rest_framework import serializers

from .models import Event, Speaker, Track


class EventSerializer(serializers.ModelSerializer):
    organizer = serializers.PrimaryKeyRelatedField(read_only=True)

    class Meta:
        model = Event
        fields = (
            "id", "title", "description", "venue_name", "venue_address", "city",
            "capacity", "start_time", "end_time", "status", "organizer",
            "created_at", "updated_at",
        )
        read_only_fields = ("id", "organizer", "created_at", "updated_at")

    def validate(self, attrs):
        start = attrs.get("start_time", getattr(self.instance, "start_time", None))
        end = attrs.get("end_time", getattr(self.instance, "end_time", None))
        if start and end and end <= start:
            raise serializers.ValidationError({"end_time": "End time must be after start time."})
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
