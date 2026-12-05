from rest_framework import serializers

from apps.events.models import Event

from .models import Registration


class EventSummarySerializer(serializers.ModelSerializer):
    class Meta:
        model = Event
        fields = ("id", "title", "venue_name", "city", "start_time", "end_time")


class RegistrationSerializer(serializers.ModelSerializer):
    event = EventSummarySerializer(read_only=True)

    class Meta:
        model = Registration
        fields = ("id", "event", "status", "registered_at", "cancelled_at")
        read_only_fields = fields


class AttendeeSerializer(serializers.ModelSerializer):
    user_id = serializers.IntegerField(source="user.id", read_only=True)
    username = serializers.CharField(source="user.username", read_only=True)
    email = serializers.EmailField(source="user.email", read_only=True)

    class Meta:
        model = Registration
        fields = ("id", "user_id", "username", "email", "status", "registered_at")
        read_only_fields = fields
