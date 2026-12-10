"""Mini calendar on the events page and the ``?date=`` filter it links to."""

from datetime import UTC, date, datetime

import pytest
from django.urls import reverse

from apps.events.models import Event

pytestmark = pytest.mark.django_db


def utc(*args):
    return datetime(*args, tzinfo=UTC)


def make_event(organizer, title, start, end, **extra):
    data = {"venue_name": "Hall A", "city": "Pekanbaru", "capacity": 10, "status": Event.Status.PUBLISHED}
    data.update(extra)
    return Event.objects.create(organizer=organizer, title=title, start_time=start, end_time=end, **data)


def get_list(client, **params):
    return client.get(reverse("web:event-list"), params)


def titles(response):
    return [e.title for e in response.context["page"].object_list]


def cells(response):
    return {c["date"]: c for week in response.context["mini"]["weeks"] for c in week}


def test_date_filter_covers_multi_day_events_including_past_ones(client, organizer):
    make_event(organizer, "Old Summit", utc(2020, 3, 10, 9), utc(2020, 3, 12, 17))
    assert titles(get_list(client, date="2020-03-11")) == ["Old Summit"]
    assert titles(get_list(client, date="2020-03-13")) == []


def test_event_ending_at_midnight_is_not_listed_on_the_next_day(client, organizer):
    make_event(organizer, "Night Hack", utc(2027, 1, 5, 20), utc(2027, 1, 6, 0))
    assert titles(get_list(client, date="2027-01-05")) == ["Night Hack"]
    assert titles(get_list(client, date="2027-01-06")) == []


def test_bad_date_is_ignored(client):
    response = get_list(client, date="2027-13-45")
    assert response.status_code == 200 and response.context["day"] is None


def test_dots_follow_the_month_and_city_filter(client, organizer):
    make_event(organizer, "Here", utc(2027, 1, 5, 9), utc(2027, 1, 5, 17))
    make_event(organizer, "There", utc(2027, 1, 7, 9), utc(2027, 1, 7, 17), city="Jakarta")
    days = cells(get_list(client, month="2027-01", city="Pekanbaru"))
    assert days[date(2027, 1, 5)]["has_events"]
    assert not days[date(2027, 1, 7)]["has_events"]


def test_drafts_do_not_leave_a_dot_for_visitors(client, organizer):
    make_event(organizer, "Secret", utc(2027, 1, 5, 9), utc(2027, 1, 5, 17), status=Event.Status.DRAFT)
    assert not cells(get_list(client, month="2027-01"))[date(2027, 1, 5)]["has_events"]


def test_day_links_keep_filters_and_toggle_off(client):
    response = get_list(client, date="2027-01-05", city="Pekanbaru", when="today", page="2")
    days = cells(response)
    assert days[date(2027, 1, 6)]["url"] == "?city=Pekanbaru&date=2027-01-06&month=2027-01"
    assert days[date(2027, 1, 5)]["url"] == "?city=Pekanbaru&month=2027-01"
    assert not any(tab["active"] for tab in response.context["tabs"])
    assert all("date=" not in tab["url"] for tab in response.context["tabs"])


def test_suggestions_respect_the_picked_day(client, organizer):
    make_event(organizer, "Django Day", utc(2027, 1, 5, 9), utc(2027, 1, 5, 17))
    url = reverse("web:event-suggest")
    assert client.get(url, {"q": "django", "date": "2027-01-05"}).json()["total"] == 1
    assert client.get(url, {"q": "django", "date": "2027-01-06"}).json()["total"] == 0
