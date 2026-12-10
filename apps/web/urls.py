from django.contrib.auth import views as auth_views
from django.urls import path

from . import views
from . import views_manage as manage
from .forms import LoginForm

app_name = "web"

urlpatterns = [
    path("", views.event_list, name="event-list"),
    path("calendar/", views.event_calendar_month, name="calendar"),
    path("events/suggest/", views.event_suggest, name="event-suggest"),
    path("events/<int:pk>/", views.event_detail, name="event-detail"),
    path("events/<int:pk>/calendar.ics", views.event_calendar, name="event-calendar"),
    path("events/<int:pk>/register/", views.event_register, name="event-register"),
    path("events/<int:pk>/cancel/", views.event_cancel, name="event-cancel"),
    path("my/registrations/", views.my_registrations, name="my-registrations"),
    # organizer pages
    path("manage/", manage.my_events, name="manage-events"),
    path("events/new/", manage.event_create, name="event-create"),
    path("events/new/ai-draft/", manage.event_ai_draft, name="event-ai-draft"),
    path("events/<int:pk>/edit/", manage.event_edit, name="event-edit"),
    path("events/<int:pk>/publish/", manage.event_publish, name="event-publish"),
    path("events/<int:pk>/delete/", manage.event_delete, name="event-delete"),
    path("events/<int:pk>/attendees/", manage.event_attendees, name="event-attendees"),
    path("events/<int:pk>/tracks/new/", manage.track_create, name="track-create"),
    path("tracks/<int:pk>/edit/", manage.track_edit, name="track-edit"),
    path("tracks/<int:pk>/delete/", manage.track_delete, name="track-delete"),
    path("events/<int:pk>/sessions/new/", manage.session_create, name="session-create"),
    path("sessions/<int:pk>/edit/", manage.session_edit, name="session-edit"),
    path("sessions/<int:pk>/delete/", manage.session_delete, name="session-delete"),
    path("speakers/", manage.speaker_list, name="speaker-list"),
    path("speakers/new/", manage.speaker_create, name="speaker-create"),
    path("speakers/<int:pk>/edit/", manage.speaker_edit, name="speaker-edit"),
    path("speakers/<int:pk>/delete/", manage.speaker_delete, name="speaker-delete"),
    path(
        "login/",
        auth_views.LoginView.as_view(template_name="web/auth/login.html", authentication_form=LoginForm,
                                     redirect_authenticated_user=True),
        name="login",
    ),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("signup/", views.signup, name="signup"),
]
