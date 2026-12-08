"""Quick tabs, generated covers, one-click publish and the mobile register bar."""

from datetime import UTC, datetime, timedelta

import pytest
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from apps.events.models import Event
from apps.registrations.models import Registration
from apps.web.templatetags.web_extras import COVERS, cover_style
from apps.web.views import quick_window

from .conftest import at, make_user

pytestmark = pytest.mark.django_db


def logged_in(user):
    client = Client()
    client.force_login(user)
    return client


def make_event(organizer, **overrides):
    data = {
        "organizer": organizer, "title": "Quick Event", "venue_name": "Hall A", "city": "Pekanbaru",
        "capacity": 10, "start_time": at(9), "end_time": at(17), "status": Event.Status.PUBLISHED,
    }
    data.update(overrides)
    return Event.objects.create(**data)


def titles(response):
    return [e.title for e in response.context["page"].object_list]


def utc(*args):
    return datetime(*args, tzinfo=UTC)


# -- quick_window (pure) ---------------------------------------------------------------------


def test_window_today_is_the_current_utc_day():
    now = utc(2026, 12, 8, 12, 30)  # Tuesday
    assert quick_window("today", now) == (utc(2026, 12, 9), now)


def test_window_weekend_from_midweek_points_to_coming_saturday():
    now = utc(2026, 12, 8, 12, 30)  # Tuesday
    assert quick_window("weekend", now) == (utc(2026, 12, 14), utc(2026, 12, 12))


def test_window_weekend_when_already_in_it():
    saturday = utc(2026, 12, 12, 10)
    sunday = utc(2026, 12, 13, 15)
    assert quick_window("weekend", saturday) == (utc(2026, 12, 14), saturday)
    assert quick_window("weekend", sunday) == (utc(2026, 12, 14), sunday)


def test_window_default_only_excludes_ended_events():
    now = utc(2026, 12, 8, 12)
    assert quick_window("", now) == (None, now)


# -- list tabs --------------------------------------------------------------------------------


def test_today_tab_keeps_running_events_and_drops_tomorrow(client, organizer):
    now = timezone.now()
    make_event(organizer, title="Running now", start_time=now - timedelta(hours=1), end_time=now + timedelta(hours=1))
    make_event(organizer, title="Tomorrow", start_time=at(9), end_time=at(17))
    make_event(organizer, title="Over", start_time=now - timedelta(hours=3), end_time=now - timedelta(hours=2))
    assert titles(client.get("/", {"when": "today"})) == ["Running now"]


def test_weekend_tab_uses_the_window(client, organizer):
    before, _ = quick_window("weekend", timezone.now())
    make_event(organizer, title="Inside", start_time=before - timedelta(hours=1), end_time=before + timedelta(hours=1))
    make_event(organizer, title="After", start_time=before + timedelta(hours=1), end_time=before + timedelta(hours=2))
    assert titles(client.get("/", {"when": "weekend"})) == ["Inside"]


def test_all_tab_includes_past_and_default_does_not(client, organizer):
    now = timezone.now()
    make_event(organizer, title="Over", start_time=now - timedelta(days=2), end_time=now - timedelta(days=1))
    make_event(organizer, title="Soon")
    assert titles(client.get("/")) == ["Soon"]
    assert titles(client.get("/", {"when": "all"})) == ["Over", "Soon"]


def test_unknown_when_value_falls_back_to_upcoming(client, organizer):
    make_event(organizer, title="Soon")
    response = client.get("/", {"when": "nonsense"})
    assert titles(response) == ["Soon"] and response.context["when"] == ""


def test_tabs_mark_the_active_one_and_keep_search_terms(client, organizer):
    make_event(organizer)
    response = client.get("/", {"when": "today", "q": "quick"})
    tabs = {t["label"]: t for t in response.context["tabs"]}
    assert [t["label"] for t in response.context["tabs"] if t["active"]] == ["Today"]
    assert tabs["This weekend"]["url"] == "?q=quick&when=weekend"
    assert tabs["Upcoming"]["url"] == "?q=quick"
    html = response.content.decode()
    assert 'aria-current="true"' in html and 'name="when" value="today"' in html


def test_plain_list_has_no_filter_state(client, organizer):
    make_event(organizer)
    response = client.get("/")
    assert response.context["has_filters"] is False
    assert [t["url"] for t in response.context["tabs"]][0] == "?"


# -- covers -----------------------------------------------------------------------------------


def test_cover_is_stable_and_cycles_through_the_palette():
    assert cover_style(3) == cover_style(3)
    assert cover_style(0) != cover_style(1)
    assert cover_style(0) == cover_style(len(COVERS))
    assert COVERS[1][0] in cover_style(1)


def test_cards_and_detail_render_a_cover(client, organizer):
    event = make_event(organizer)
    assert "linear-gradient" in client.get("/").content.decode()
    assert "linear-gradient" in client.get(reverse("web:event-detail", args=[event.pk])).content.decode()


# -- publish ----------------------------------------------------------------------------------


def test_owner_can_publish_a_draft(organizer):
    event = make_event(organizer, status=Event.Status.DRAFT)
    response = logged_in(organizer).post(reverse("web:event-publish", args=[event.pk]), follow=True)
    event.refresh_from_db()
    assert event.status == Event.Status.PUBLISHED
    assert "now published" in response.content.decode()


def test_publish_from_manage_list_returns_there(organizer):
    event = make_event(organizer, status=Event.Status.DRAFT)
    response = logged_in(organizer).post(reverse("web:event-publish", args=[event.pk]), {"next": "manage"})
    assert response.status_code == 302 and response.url == reverse("web:manage-events")


def test_publish_button_only_for_drafts(organizer):
    draft = make_event(organizer, title="D", status=Event.Status.DRAFT)
    live = make_event(organizer, title="L")
    owner = logged_in(organizer)
    assert b"event-publish" not in owner.get(reverse("web:event-detail", args=[live.pk])).content
    draft_page = owner.get(reverse("web:event-detail", args=[draft.pk])).content
    assert reverse("web:event-publish", args=[draft.pk]).encode() in draft_page
    manage = owner.get(reverse("web:manage-events")).content
    assert manage.count(b"/publish/") == 1


def test_only_drafts_can_be_published(organizer):
    event = make_event(organizer, status=Event.Status.CANCELLED)
    response = logged_in(organizer).post(reverse("web:event-publish", args=[event.pk]), follow=True)
    event.refresh_from_db()
    assert event.status == Event.Status.CANCELLED
    assert "Only draft events can be published" in response.content.decode()


def test_ended_draft_cannot_be_published(organizer):
    now = timezone.now()
    event = make_event(
        organizer, status=Event.Status.DRAFT, start_time=now - timedelta(days=2), end_time=now - timedelta(days=1)
    )
    response = logged_in(organizer).post(reverse("web:event-publish", args=[event.pk]), follow=True)
    event.refresh_from_db()
    assert event.status == Event.Status.DRAFT
    assert "already ended" in response.content.decode()


def test_publish_permissions(organizer, other_organizer, attendee):
    event = make_event(organizer, status=Event.Status.DRAFT)
    url = reverse("web:event-publish", args=[event.pk])
    assert logged_in(attendee).post(url).status_code == 403
    assert logged_in(other_organizer).post(url).status_code == 404  # another organizer's draft stays hidden
    assert Client().post(url).status_code == 302  # login redirect
    assert logged_in(organizer).get(url).status_code == 405
    event.refresh_from_db()
    assert event.status == Event.Status.DRAFT


# -- mobile register bar ----------------------------------------------------------------------


def test_mobile_bar_states(organizer, attendee):
    event = make_event(organizer, capacity=2)
    url = reverse("web:event-detail", args=[event.pk])
    assert b'id="mobile-cta"' in Client().get(url).content
    assert b"Reserve seat" in logged_in(attendee).get(url).content
    Registration.objects.create(event=event, user=attendee)
    assert "✓ Registered" in logged_in(attendee).get(url).content.decode().split('id="mobile-cta"')[1]
    Registration.objects.create(event=event, user=make_user("late"))
    assert "Full" in logged_in(make_user("third")).get(url).content.decode().split('id="mobile-cta"')[1]


def test_mobile_bar_hidden_when_registration_is_closed(organizer):
    now = timezone.now()
    past = make_event(organizer, title="Old", start_time=now - timedelta(days=2), end_time=now - timedelta(days=1))
    draft = make_event(organizer, title="Draft", status=Event.Status.DRAFT)
    assert b"mobile-cta" not in logged_in(organizer).get(reverse("web:event-detail", args=[past.pk])).content
    assert b"mobile-cta" not in logged_in(organizer).get(reverse("web:event-detail", args=[draft.pk])).content
