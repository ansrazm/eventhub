"""Search across the schedule, the suggestion details and the way out of a date filter."""

from datetime import UTC, datetime

import pytest
from django.urls import reverse

from apps.events.models import Event, Session, Speaker, Track

pytestmark = pytest.mark.django_db


@pytest.fixture
def conference(organizer):
    event = Event.objects.create(
        organizer=organizer, title="PyCon", venue_name="Hall", venue_address="UNRI campus", city="Pekanbaru",
        capacity=10, status=Event.Status.PUBLISHED,
        start_time=datetime(2027, 1, 5, 9, tzinfo=UTC), end_time=datetime(2027, 1, 5, 17, tzinfo=UTC),
    )
    track = Track.objects.create(event=event, name="Backend")
    speaker = Speaker.objects.create(name="Rina Wijaya", email="rina@example.com")
    for hour, title in ((9, "Scaling Django"), (10, "Django locks")):
        session = Session.objects.create(
            event=event, track=track, title=title,
            start_time=datetime(2027, 1, 5, hour, tzinfo=UTC), end_time=datetime(2027, 1, 5, hour + 1, tzinfo=UTC),
        )
        session.speakers.add(speaker)
    return event


def suggest(client, q):
    return client.get(reverse("web:event-suggest"), {"q": q}).json()


@pytest.mark.parametrize("q, reason", [
    ("django", "Session: Scaling Django"),
    ("rina", "Speaker: Rina Wijaya"),
    ("unri", "Address: UNRI campus"),
])
def test_finds_an_event_once_and_says_why(client, conference, q, reason):
    data = suggest(client, q)
    assert data["total"] == 1
    assert [r["match"] for r in data["results"]] == [reason]


def test_a_title_hit_needs_no_reason(client, conference):
    assert suggest(client, "pycon")["results"][0]["match"] == ""


def test_date_filter_can_be_removed_keeping_the_other_filters(client, conference):
    response = client.get(reverse("web:event-list"), {"date": "2027-01-05", "city": "Pekanbaru"})
    assert response.context["clear_date_url"] == "?city=Pekanbaru"
    assert "Show all dates" in response.content.decode()
    assert "Show all dates" not in client.get(reverse("web:event-list")).content.decode()
