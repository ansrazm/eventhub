from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import generics, permissions, status
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.events.views import visible_events

from . import services
from .models import Registration
from .serializers import AttendeeSerializer, RegistrationSerializer


class EventRegisterView(APIView):
    """Register (POST) or cancel (DELETE) the current user's seat in an event."""

    permission_classes = (permissions.IsAuthenticated,)

    @extend_schema(request=None, responses={201: RegistrationSerializer})
    def post(self, request, event_id):
        event = get_object_or_404(visible_events(request.user), pk=event_id)
        reg = services.register_user(event.pk, request.user)
        return Response(RegistrationSerializer(reg).data, status=status.HTTP_201_CREATED)

    @extend_schema(request=None, responses={204: None})
    def delete(self, request, event_id):
        event = get_object_or_404(visible_events(request.user), pk=event_id)
        services.cancel_registration(event.pk, request.user)
        return Response(status=status.HTTP_204_NO_CONTENT)


class MyRegistrationsView(generics.ListAPIView):
    serializer_class = RegistrationSerializer
    permission_classes = (permissions.IsAuthenticated,)
    filterset_fields = ("status", "event")
    ordering_fields = ("registered_at",)

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Registration.objects.none()
        return Registration.objects.filter(user=self.request.user).select_related("event")


class EventAttendeesView(generics.ListAPIView):
    """Attendee list: only the event's organizer (or staff)."""

    serializer_class = AttendeeSerializer
    permission_classes = (permissions.IsAuthenticated,)
    filterset_fields = ("status",)
    search_fields = ("user__username", "user__email")
    ordering_fields = ("registered_at",)

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Registration.objects.none()
        event = get_object_or_404(visible_events(self.request.user), pk=self.kwargs["event_id"])
        user = self.request.user
        if not (user.is_staff or event.organizer_id == user.id):
            raise PermissionDenied("Only the event organizer can view attendees.")
        return Registration.objects.filter(event=event).select_related("user")
