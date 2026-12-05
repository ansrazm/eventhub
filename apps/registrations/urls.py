from django.urls import path

from .views import EventAttendeesView, EventRegisterView, MyRegistrationsView

urlpatterns = [
    path("events/<int:event_id>/register/", EventRegisterView.as_view(), name="event-register"),
    path("events/<int:event_id>/attendees/", EventAttendeesView.as_view(), name="event-attendees"),
    path("me/registrations/", MyRegistrationsView.as_view(), name="my-registrations"),
]
