from datetime import timedelta

import pytest
from django.contrib.auth import get_user_model
from django.test import Client
from django.utils import timezone

from apps.events.models import Event, Session
from apps.registrations.models import Registration

from .conftest import PASSWORD, at

pytestmark = pytest.mark.django_db
User = get_user_model()


def logged_in(user):
    c = Client()
    c.force_login(user)
    return c


def msgs(response):
    return [str(m) for m in response.context["messages"]]


def make_event(organizer, **over):
    data = dict(title="E", venue_name="v", capacity=5, start_time=at(9), end_time=at(18), organizer=organizer)
    data.update(over)
    return Event.objects.create(**data)


# ---------- browsing ----------
def test_list_shows_published_hides_drafts_and_past(client, organizer, event):
    make_event(organizer, title="Hidden Draft", status="draft")
    make_event(organizer, title="Old One", start_time=timezone.now() - timedelta(days=5),
               end_time=timezone.now() - timedelta(days=4))
    html = client.get("/").content.decode()
    assert "PyCon Test" in html and "Hidden Draft" not in html and "Old One" not in html
    assert "Old One" in client.get("/", {"when": "all"}).content.decode()


def test_list_search_and_city_filter(client, organizer, event):
    make_event(organizer, title="Go Meetup", city="Bandung")
    assert "Go Meetup" not in client.get("/", {"q": "pycon"}).content.decode()
    html = client.get("/", {"city": "bandung"}).content.decode()
    assert "Go Meetup" in html and "PyCon Test" not in html


def test_list_pagination_keeps_filters(client, organizer):
    for i in range(11):
        make_event(organizer, title=f"Conf {i:02d}", city="Jakarta")
    first = client.get("/", {"city": "Jakarta"})
    assert len(first.context["page"].object_list) == 9 and "city=Jakarta&page=2" in first.content.decode()
    assert len(client.get("/", {"city": "Jakarta", "page": 2}).context["page"].object_list) == 2


def test_list_has_constant_query_count(client, organizer, django_assert_max_num_queries):
    for i in range(8):
        make_event(organizer, title=f"E{i}")
    with django_assert_max_num_queries(8):
        client.get("/")


def test_empty_state(client, db):
    assert "No upcoming events yet" in client.get("/").content.decode()
    assert "No events match your filters" in client.get("/", {"q": "nothing"}).content.decode()


def test_detail_renders_schedule_with_speakers(client, event, track_a, speaker):
    s = Session.objects.create(event=event, track=track_a, title="Scaling Django", start_time=at(10), end_time=at(11))
    s.speakers.add(speaker)
    html = client.get(f"/events/{event.pk}/").content.decode()
    assert "Scaling Django" in html and "Backend" in html and "Ada Lovelace" in html
    assert "10:00–11:00" in html


def test_detail_shows_seats_left(client, event, attendee):
    Registration.objects.create(event=event, user=attendee)
    assert client.get(f"/events/{event.pk}/").context["seats_left"] == 1


def test_draft_event_is_404_for_outsiders_but_visible_to_owner(client, event, organizer):
    event.status = "draft"
    event.save()
    assert client.get(f"/events/{event.pk}/").status_code == 404
    assert logged_in(organizer).get(f"/events/{event.pk}/").status_code == 200


# ---------- registration ----------
def test_register_requires_login(client, event):
    res = client.post(f"/events/{event.pk}/register/")
    assert res.status_code == 302 and res.url.startswith("/login/?next=")


def test_register_and_cancel_flow(attendee, event):
    c = logged_in(attendee)
    res = c.post(f"/events/{event.pk}/register/", follow=True)
    assert "registered for PyCon Test" in msgs(res)[0]
    assert "You&#x27;re registered" in res.content.decode() or "You're registered" in res.content.decode()
    assert Registration.objects.get(event=event, user=attendee).status == "confirmed"

    res = c.post(f"/events/{event.pk}/cancel/", follow=True)
    assert "was cancelled" in msgs(res)[0]
    assert Registration.objects.get(event=event, user=attendee).status == "cancelled"


def test_duplicate_and_full_show_friendly_errors(event, attendee, attendee2, other_organizer):
    event.capacity = 2
    event.save()
    c1 = logged_in(attendee)
    c1.post(f"/events/{event.pk}/register/")
    assert any("already registered" in m for m in msgs(c1.post(f"/events/{event.pk}/register/", follow=True)))
    logged_in(attendee2).post(f"/events/{event.pk}/register/")
    res = logged_in(other_organizer).post(f"/events/{event.pk}/register/", follow=True)
    assert any("full" in m for m in msgs(res))
    assert "This event is full" in res.content.decode()
    assert Registration.objects.filter(event=event, status="confirmed").count() == 2


def test_cancel_without_registration_shows_error(attendee, event):
    res = logged_in(attendee).post(f"/events/{event.pk}/cancel/", follow=True)
    assert "no active registration" in msgs(res)[0]


def test_register_and_cancel_reject_get(attendee, event):
    c = logged_in(attendee)
    assert c.get(f"/events/{event.pk}/register/").status_code == 405
    assert c.get(f"/events/{event.pk}/cancel/").status_code == 405


def test_csrf_is_enforced_on_register(attendee, event):
    c = Client(enforce_csrf_checks=True)
    c.force_login(attendee)
    assert c.post(f"/events/{event.pk}/register/").status_code == 403


def test_closed_event_offers_no_register_button(client, event):
    Event.objects.filter(pk=event.pk).update(start_time=timezone.now() - timedelta(days=2),
                                             end_time=timezone.now() - timedelta(days=1))
    html = client.get(f"/events/{event.pk}/").content.decode()
    assert "Registration is closed" in html and "Reserve my seat" not in html


def test_my_registrations_lists_upcoming_and_history(attendee, event, organizer):
    other = make_event(organizer, title="Second")
    Registration.objects.create(event=event, user=attendee)
    Registration.objects.create(event=other, user=attendee, status="cancelled")
    res = logged_in(attendee).get("/my/registrations/")
    assert [r.event.title for r in res.context["upcoming"]] == ["PyCon Test"]
    assert [r.event.title for r in res.context["history"]] == ["Second"]


def test_cancel_from_my_page_redirects_back(attendee, event):
    Registration.objects.create(event=event, user=attendee)
    res = logged_in(attendee).post(f"/events/{event.pk}/cancel/", {"next": "my"})
    assert res.status_code == 302 and res.url == "/my/registrations/"


def test_my_registrations_requires_login(client):
    assert client.get("/my/registrations/").status_code == 302


# ---------- auth ----------
def test_signup_creates_attendee_and_logs_in(client, db):
    res = client.post("/signup/", {
        "username": "newbie", "email": "NEW@example.com", "first_name": "N", "last_name": "B",
        "password1": PASSWORD, "password2": PASSWORD, "role": "organizer",
    })
    assert res.status_code == 302
    user = User.objects.get(username="newbie")
    assert user.role == "attendee" and user.email == "new@example.com" and not user.is_staff
    assert client.get("/my/registrations/").status_code == 200  # session established


def test_signup_rejects_duplicate_email_and_weak_password(client, attendee):
    data = {"username": "x", "email": attendee.email, "password1": PASSWORD, "password2": PASSWORD}
    assert "already exists" in client.post("/signup/", data).content.decode()
    data = {"username": "y", "email": "y@example.com", "password1": "123", "password2": "123"}
    assert client.post("/signup/", data).status_code == 200 and not User.objects.filter(username="y").exists()


def test_login_logout_flow(client, attendee, event):
    res = client.post("/login/", {"username": "attendee", "password": PASSWORD, "next": f"/events/{event.pk}/"})
    assert res.status_code == 302 and res.url == f"/events/{event.pk}/"
    assert client.get("/logout/").status_code == 405  # logout must be POST
    assert client.post("/logout/").status_code == 302
    assert client.get("/my/registrations/").status_code == 302


def test_bad_login_shows_error(client, attendee):
    res = client.post("/login/", {"username": "attendee", "password": "nope"})
    assert res.status_code == 200 and "Please enter a correct" in res.content.decode()


def test_signed_in_user_is_redirected_away_from_signup(attendee):
    assert logged_in(attendee).get("/signup/").status_code == 302
