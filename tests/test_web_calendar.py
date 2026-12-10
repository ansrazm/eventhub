from datetime import UTC, datetime

import pytest
from django.urls import reverse

from apps.events.models import Event

from .test_web_manage import logged_in

pytestmark = pytest.mark.django_db


def make_event(organizer, title, start, end, **extra):
    extra.setdefault("status", Event.Status.PUBLISHED)
    return Event.objects.create(
        organizer=organizer, title=title, venue_name="Hall", capacity=10,
        start_time=datetime(*start, tzinfo=UTC), end_time=datetime(*end, tzinfo=UTC), **extra,
    )


def month(client, value=None):
    return client.get(reverse("web:calendar"), {"month": value} if value else {})


def test_calendar_is_public_and_defaults_to_the_current_month(client):
    page = month(client)
    assert page.status_code == 200 and b"Events calendar" in page.content
    assert page.context["is_current"] is True


@pytest.mark.parametrize("raw", ["garbage", "2027-13", "2027-00", "99999-01", "2027", "-", "2027-1-1"])
def test_bad_month_falls_back_to_the_current_month(client, raw):
    page = month(client, raw)
    assert page.status_code == 200 and page.context["is_current"] is True


def test_event_shows_in_its_month_only(client, organizer):
    make_event(organizer, "Feb Summit", (2027, 2, 10, 9), (2027, 2, 10, 17))
    assert b"Feb Summit" in month(client, "2027-02").content
    assert b"Feb Summit" not in month(client, "2027-04").content


def test_multi_day_event_fills_every_day_it_covers(client, organizer):
    make_event(organizer, "Long Fest", (2027, 2, 10, 9), (2027, 2, 12, 17))
    days = [c["date"].day for w in month(client, "2027-02").context["grid"] for c in w if c["events"]]
    assert days == [10, 11, 12]


def test_event_ending_at_midnight_does_not_spill_into_the_next_day(client, organizer):
    make_event(organizer, "Late Night", (2027, 2, 10, 20), (2027, 2, 11, 0))
    days = [c["date"].day for w in month(client, "2027-02").context["grid"] for c in w if c["events"]]
    assert days == [10]


def test_busy_day_collapses_into_a_more_link(client, organizer):
    for i in range(5):
        make_event(organizer, f"Talk {i}", (2027, 2, 10, 8 + i), (2027, 2, 10, 9 + i))
    cell = next(c for w in month(client, "2027-02").context["grid"] for c in w if c["events"])
    assert len(cell["events"]) == 3 and cell["more"] == 2


def test_drafts_are_hidden_from_visitors_but_shown_to_their_owner(client, organizer):
    make_event(organizer, "Secret", (2027, 2, 10, 9), (2027, 2, 10, 10), status=Event.Status.DRAFT)
    assert b"Secret" not in month(client, "2027-02").content
    assert b"Secret" in month(logged_in(organizer), "2027-02").content


def test_month_navigation_links_wrap_the_year(client):
    page = month(client, "2027-01")
    assert page.context["prev_month"] == "2026-12" and page.context["next_month"] == "2027-02"


def test_event_links_carry_a_back_link_to_the_calendar(client, organizer):
    event = make_event(organizer, "Back Test", (2027, 2, 10, 9), (2027, 2, 10, 10))
    page = month(client, "2027-02")
    assert f"/events/{event.pk}/?back=" in page.content.decode()
    detail = client.get(reverse("web:event-detail", args=[event.pk]), {"back": "/calendar/?month=2027-02"})
    assert detail.context["back_label"] == "Calendar" and detail.context["back_url"] == "/calendar/?month=2027-02"


def test_list_and_calendar_link_to_each_other(client):
    assert reverse("web:calendar").encode() in client.get(reverse("web:event-list")).content
    assert reverse("web:event-list").encode() in month(client).content
