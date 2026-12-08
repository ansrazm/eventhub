from datetime import timedelta

import pytest
from django.contrib.auth import get_user_model
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from apps.events.models import Event
from apps.registrations.models import Registration
from apps.web.ics import _escape, _fold, build_event_ics
from apps.web.templatetags.web_extras import seat_status, when_label

from .conftest import at, make_user

pytestmark = pytest.mark.django_db
User = get_user_model()


def logged_in(user):
    client = Client()
    client.force_login(user)
    return client


def make_event(organizer, **overrides):
    data = {
        "organizer": organizer, "title": "PyCon, Riau; 2027", "venue_name": "Hall A", "venue_address": "Jl. X",
        "city": "Pekanbaru", "capacity": 10, "start_time": at(9), "end_time": at(17),
        "description": "Line one\nLine two, with; punctuation", "status": Event.Status.PUBLISHED,
    }
    data.update(overrides)
    return Event.objects.create(**data)


def fill(event, count):
    for i in range(count):
        Registration.objects.create(event=event, user=make_user(f"filler{event.pk}_{i}"))


# -- calendar download --------------------------------------------------------------------


def test_calendar_download_is_valid_and_escaped(organizer):
    event = make_event(organizer)
    response = Client().get(reverse("web:event-calendar", args=[event.pk]))
    body = response.content.decode()
    assert response.status_code == 200
    assert response["Content-Type"].startswith("text/calendar")
    assert f'filename="event-{event.pk}.ics"' in response["Content-Disposition"]
    assert body.startswith("BEGIN:VCALENDAR\r\n") and body.endswith("END:VCALENDAR\r\n")
    assert f"DTSTART:{event.start_time:%Y%m%dT%H%M%SZ}" in body
    assert "SUMMARY:PyCon\\, Riau\\; 2027" in body
    assert "DESCRIPTION:Line one\\nLine two\\, with\\; punctuation" in body
    assert f"/events/{event.pk}/" in body


def test_calendar_respects_draft_visibility(organizer, attendee):
    draft = make_event(organizer, status=Event.Status.DRAFT)
    url = reverse("web:event-calendar", args=[draft.pk])
    assert Client().get(url).status_code == 404
    assert logged_in(attendee).get(url).status_code == 404
    assert logged_in(organizer).get(url).status_code == 200


def test_ics_helpers_fold_long_lines_without_breaking_characters():
    assert _escape("a\\b;c,d\r\ne") == "a\\\\b\\;c\\,d\\ne"
    folded = _fold("DESCRIPTION:" + "é" * 100)
    for line in folded.split("\r\n"):
        assert len(line.encode("utf-8")) <= 75
    assert folded.replace("\r\n ", "") == "DESCRIPTION:" + "é" * 100


def test_ics_marks_cancelled_events(organizer):
    event = make_event(organizer, status=Event.Status.CANCELLED)
    assert "STATUS:CANCELLED" in build_event_ics(event, "http://x/")


# -- labels --------------------------------------------------------------------------------


def test_when_label_variants():
    now = timezone.now()
    assert when_label(now - timedelta(hours=1), now + timedelta(hours=1)) == "Happening now"
    assert when_label(now - timedelta(days=2), now - timedelta(days=1)) == "Ended"
    assert when_label(now + timedelta(days=1), now + timedelta(days=1, hours=2)) == "Tomorrow"
    assert when_label(now + timedelta(days=5), now + timedelta(days=5, hours=2)) == "In 5 days"


def test_seat_status_thresholds():
    assert seat_status(10, 10) == "full"
    assert seat_status(8, 10) == "low"  # exactly 20% left
    assert seat_status(7, 10) == "ok"
    assert seat_status(11, 10) == "full"


# -- list & cards ----------------------------------------------------------------------------


def test_cards_show_registered_full_and_low_badges(organizer, attendee):
    full = make_event(organizer, title="Full one", capacity=1)
    low = make_event(organizer, title="Low one", capacity=5)
    mine = make_event(organizer, title="Mine", capacity=50)
    fill(full, 1)
    fill(low, 4)
    Registration.objects.create(event=mine, user=attendee)
    html = logged_in(attendee).get(reverse("web:event-list")).content.decode()
    assert "Few seats left" in html and ">Full<" in html and "✓ Registered" in html
    anonymous = Client().get(reverse("web:event-list")).content.decode()
    assert "✓ Registered" not in anonymous


def test_list_shows_count_and_clear_filters(organizer):
    make_event(organizer, title="Alpha")
    plain = Client().get(reverse("web:event-list"))
    assert plain.context["total"] == 1 and b"Clear filters" not in plain.content
    filtered = Client().get(reverse("web:event-list"), {"q": "zzz"})
    assert b"No events match your filters" in filtered.content and b"Clear filters" in filtered.content
    empty = Client().get(reverse("web:event-list"), {"city": ""})
    assert empty.status_code == 200


def test_detail_page_has_calendar_link_and_low_seat_hint(organizer):
    event = make_event(organizer, capacity=5)
    fill(event, 4)
    html = Client().get(reverse("web:event-detail", args=[event.pk])).content.decode()
    assert reverse("web:event-calendar", args=[event.pk]) in html
    assert "Only 1 seat left" in html


# -- auth flow -------------------------------------------------------------------------------


def test_signup_returns_to_the_page_the_user_came_from(organizer):
    event = make_event(organizer)
    nxt = reverse("web:event-detail", args=[event.pk])
    payload = {
        "username": "newbie", "email": "newbie@example.com", "first_name": "N", "last_name": "B",
        "password1": "Str0ng-Passw0rd!", "password2": "Str0ng-Passw0rd!", "next": nxt,
    }
    response = Client().post(reverse("web:signup"), payload)
    assert response.status_code == 302 and response["Location"] == nxt


def test_signup_ignores_unsafe_next():
    payload = {
        "username": "newbie", "email": "newbie@example.com", "first_name": "N", "last_name": "B",
        "password1": "Str0ng-Passw0rd!", "password2": "Str0ng-Passw0rd!", "next": "https://evil.example/",
    }
    assert Client().post(reverse("web:signup"), payload)["Location"] == reverse("web:event-list")


def test_login_and_signup_links_carry_next():
    html = Client().get(reverse("web:login"), {"next": "/events/3/"}).content.decode()
    assert "signup/?next=/events/3/" in html.replace("%2F", "/")
    html = Client().get(reverse("web:signup"), {"next": "/events/3/"}).content.decode()
    assert "login/?next=/events/3/" in html.replace("%2F", "/")


# -- layout & accessibility --------------------------------------------------------------------


def test_layout_has_skip_link_mobile_menu_and_double_submit_guard():
    html = Client().get(reverse("web:event-list")).content.decode()
    assert "Skip to content" in html and 'id="main"' in html
    assert "<details" in html and "Menu" in html
    assert "dataset.submitting" in html


# -- admin hardening ---------------------------------------------------------------------------


def test_registrations_cannot_be_created_or_edited_in_admin(organizer, attendee):
    event = make_event(organizer)
    reg = Registration.objects.create(event=event, user=attendee)
    admin_client = logged_in(make_user("root", is_staff=True, is_superuser=True))
    assert admin_client.get("/admin/registrations/registration/add/").status_code == 403
    change = admin_client.get(f"/admin/registrations/registration/{reg.pk}/change/")
    assert change.status_code == 200 and b'name="status"' not in change.content
