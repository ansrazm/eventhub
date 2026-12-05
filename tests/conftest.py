from datetime import timedelta

import pytest
from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework.test import APIClient

from apps.events.models import Event, Speaker, Track

User = get_user_model()
PASSWORD = "Str0ng-Passw0rd!"


def make_user(username, role=User.Role.ATTENDEE, **extra):
    return User.objects.create_user(
        username=username, email=f"{username}@example.com", password=PASSWORD, role=role, **extra
    )


def client_for(user=None):
    client = APIClient()
    if user:
        client.force_authenticate(user)
    return client


def base_time():
    """Tomorrow 09:00 UTC; events/sessions are built relative to this."""
    return (timezone.now() + timedelta(days=1)).replace(hour=9, minute=0, second=0, microsecond=0)


def at(hour, minute=0):
    return base_time().replace(hour=hour, minute=minute)


@pytest.fixture
def anon():
    return client_for()


@pytest.fixture
def organizer(db):
    return make_user("organizer", User.Role.ORGANIZER)


@pytest.fixture
def other_organizer(db):
    return make_user("organizer2", User.Role.ORGANIZER)


@pytest.fixture
def attendee(db):
    return make_user("attendee")


@pytest.fixture
def attendee2(db):
    return make_user("attendee2")


@pytest.fixture
def staff(db):
    return make_user("admin", User.Role.ATTENDEE, is_staff=True)


@pytest.fixture
def org_client(organizer):
    return client_for(organizer)


@pytest.fixture
def att_client(attendee):
    return client_for(attendee)


@pytest.fixture
def event(organizer):
    return Event.objects.create(
        title="PyCon Test", description="d", venue_name="Hall A", city="Pekanbaru",
        capacity=2, start_time=at(9), end_time=at(18), organizer=organizer,
    )


@pytest.fixture
def track_a(event):
    return Track.objects.create(event=event, name="Backend", room="R1")


@pytest.fixture
def track_b(event):
    return Track.objects.create(event=event, name="Frontend", room="R2")


@pytest.fixture
def speaker(db):
    return Speaker.objects.create(name="Ada Lovelace", email="ada@example.com")


@pytest.fixture
def speaker2(db):
    return Speaker.objects.create(name="Alan Turing", email="alan@example.com")
