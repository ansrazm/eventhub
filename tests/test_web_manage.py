from unittest import mock

import pytest
from django.contrib.auth import get_user_model
from django.test import Client
from django.urls import reverse

from apps.events.models import Event, Session, Speaker, Track
from apps.registrations.models import Registration

from .conftest import at, make_user

pytestmark = pytest.mark.django_db
User = get_user_model()


def logged_in(user):
    client = Client()
    client.force_login(user)
    return client


def dt(value):
    return value.strftime("%Y-%m-%dT%H:%M")


def event_payload(**overrides):
    data = {
        "title": "Django Day", "description": "All about Django", "venue_name": "Hall 1",
        "venue_address": "Jl. Sudirman", "city": "Pekanbaru", "capacity": 50,
        "start_time": dt(at(9)), "end_time": dt(at(17)), "status": "published",
    }
    data.update(overrides)
    return data


def session_payload(track, **overrides):
    data = {"track": track.pk, "title": "Talk", "description": "", "start_time": dt(at(10)), "end_time": dt(at(11))}
    data.update(overrides)
    return data


@pytest.fixture
def event(organizer):
    return Event.objects.create(
        organizer=organizer, title="PyCon", venue_name="Hall", city="Pekanbaru", capacity=10,
        start_time=at(9), end_time=at(17), status=Event.Status.PUBLISHED,
    )


@pytest.fixture
def track(event):
    return Track.objects.create(event=event, name="Backend", room="A")


@pytest.fixture
def speaker(db):
    return Speaker.objects.create(name="Rina", email="rina@example.com")


def form_errors(response):
    return " ".join(str(e) for errs in response.context["form"].errors.values() for e in errs)


# -- access control -----------------------------------------------------------------------


@pytest.mark.parametrize("name", ["manage-events", "event-create", "speaker-list", "speaker-create"])
def test_anonymous_is_sent_to_login(name):
    response = Client().get(reverse(f"web:{name}"))
    assert response.status_code == 302 and response["Location"].startswith(reverse("web:login"))


@pytest.mark.parametrize("name", ["manage-events", "event-create", "speaker-list", "speaker-create"])
def test_attendee_gets_403(attendee, name):
    assert logged_in(attendee).get(reverse(f"web:{name}")).status_code == 403


def test_attendee_cannot_post_event(attendee):
    response = logged_in(attendee).post(reverse("web:event-create"), event_payload())
    assert response.status_code == 403 and not Event.objects.exists()


def test_other_organizer_cannot_touch_event(other_organizer, event, track):
    client = logged_in(other_organizer)
    assert client.get(reverse("web:event-edit", args=[event.pk])).status_code == 403
    assert client.post(reverse("web:event-delete", args=[event.pk])).status_code == 403
    assert client.get(reverse("web:track-create", args=[event.pk])).status_code == 403
    assert client.post(reverse("web:track-delete", args=[track.pk])).status_code == 403
    assert Event.objects.filter(pk=event.pk).exists() and Track.objects.filter(pk=track.pk).exists()


def test_draft_of_another_organizer_is_404_not_403(other_organizer, event):
    Event.objects.filter(pk=event.pk).update(status=Event.Status.DRAFT)
    assert logged_in(other_organizer).get(reverse("web:event-edit", args=[event.pk])).status_code == 404


def test_staff_can_manage_any_event(event):
    admin = make_user("boss", is_staff=True)
    assert logged_in(admin).get(reverse("web:event-edit", args=[event.pk])).status_code == 200


def test_delete_requires_post(organizer, event):
    assert logged_in(organizer).get(reverse("web:event-delete", args=[event.pk])).status_code == 405


# -- events -------------------------------------------------------------------------------


def test_create_event_sets_owner_and_redirects(organizer):
    response = logged_in(organizer).post(reverse("web:event-create"), event_payload())
    event = Event.objects.get()
    assert response.status_code == 302 and response["Location"] == reverse("web:event-detail", args=[event.pk])
    assert event.organizer == organizer and event.capacity == 50


def test_create_event_ignores_forged_organizer_field(organizer, other_organizer):
    logged_in(organizer).post(reverse("web:event-create"), event_payload(organizer=other_organizer.pk))
    assert Event.objects.get().organizer == organizer


def test_create_event_validation_errors(organizer):
    client = logged_in(organizer)
    bad_dates = client.post(reverse("web:event-create"), event_payload(end_time=dt(at(8))))
    assert bad_dates.status_code == 200 and "End time must be after start time" in form_errors(bad_dates)
    zero = client.post(reverse("web:event-create"), event_payload(capacity=0))
    assert "capacity" in zero.context["form"].errors
    assert not Event.objects.exists()


def test_edit_event_cannot_drop_capacity_below_registrations(organizer, event, attendee, attendee2):
    for user in (attendee, attendee2):
        Registration.objects.create(event=event, user=user)
    client = logged_in(organizer)
    response = client.post(reverse("web:event-edit", args=[event.pk]), event_payload(capacity=1))
    assert "2 confirmed registrations" in form_errors(response)
    ok = client.post(reverse("web:event-edit", args=[event.pk]), event_payload(capacity=2, title="Renamed"))
    assert ok.status_code == 302
    event.refresh_from_db()
    assert (event.capacity, event.title) == (2, "Renamed")


def test_edit_event_cannot_shrink_window_past_existing_sessions(organizer, event, track):
    Session.objects.create(event=event, track=track, title="Late", start_time=at(15), end_time=at(16))
    response = logged_in(organizer).post(
        reverse("web:event-edit", args=[event.pk]), event_payload(end_time=dt(at(12)))
    )
    assert "fall outside the new time window" in form_errors(response)


def test_delete_event(organizer, event, track):
    response = logged_in(organizer).post(reverse("web:event-delete", args=[event.pk]))
    assert response.status_code == 302 and response["Location"] == reverse("web:manage-events")
    assert not Event.objects.exists() and not Track.objects.exists()


def test_my_events_scopes_to_owner_and_staff_sees_all(organizer, other_organizer, event):
    Event.objects.create(
        organizer=other_organizer, title="Theirs", venue_name="X", capacity=5, start_time=at(9), end_time=at(10)
    )
    mine = logged_in(organizer).get(reverse("web:manage-events"))
    assert [e.title for e in mine.context["events"]] == ["PyCon"]
    staff = logged_in(make_user("boss", is_staff=True)).get(reverse("web:manage-events"))
    assert len(staff.context["events"]) == 2


def test_attendees_page_lists_confirmed_only(organizer, other_organizer, event, attendee, attendee2):
    Registration.objects.create(event=event, user=attendee)
    Registration.objects.create(event=event, user=attendee2, status=Registration.Status.CANCELLED)
    url = reverse("web:event-attendees", args=[event.pk])
    page = logged_in(organizer).get(url)
    assert [r.user for r in page.context["registrations"]] == [attendee]
    assert b"attendee@example.com" in page.content
    assert logged_in(other_organizer).get(url).status_code == 403


# -- tracks -------------------------------------------------------------------------------


def test_track_create_and_duplicate_name(organizer, event):
    client = logged_in(organizer)
    url = reverse("web:track-create", args=[event.pk])
    assert client.post(url, {"name": "Data", "room": "B", "description": ""}).status_code == 302
    dup = client.post(url, {"name": "data", "room": "", "description": ""})
    assert dup.status_code == 200 and "already has a track" in form_errors(dup)
    assert Track.objects.filter(event=event).count() == 1


def test_track_edit_keeps_own_name_and_delete_cascades(organizer, event, track):
    client = logged_in(organizer)
    assert client.post(reverse("web:track-edit", args=[track.pk]), {"name": "Backend", "room": "Z"}).status_code == 302
    track.refresh_from_db()
    assert track.room == "Z"
    Session.objects.create(event=event, track=track, title="S", start_time=at(10), end_time=at(11))
    client.post(reverse("web:track-delete", args=[track.pk]))
    assert not Track.objects.exists() and not Session.objects.exists()


# -- sessions -----------------------------------------------------------------------------


def test_schedule_session_with_speakers(organizer, event, track, speaker):
    response = logged_in(organizer).post(
        reverse("web:session-create", args=[event.pk]), session_payload(track, speakers=[speaker.pk])
    )
    assert response.status_code == 302
    session = Session.objects.get()
    assert session.event == event and list(session.speakers.all()) == [speaker]


def test_overlap_in_same_track_is_rejected_but_back_to_back_is_fine(organizer, event, track):
    client = logged_in(organizer)
    url = reverse("web:session-create", args=[event.pk])
    assert client.post(url, session_payload(track)).status_code == 302
    clash = client.post(url, session_payload(track, title="Clash", start_time=dt(at(10, 30)), end_time=dt(at(11, 30))))
    assert clash.status_code == 200 and "Overlaps with session 'Talk'" in form_errors(clash)
    adjacent = client.post(url, session_payload(track, title="Next", start_time=dt(at(11)), end_time=dt(at(12))))
    assert adjacent.status_code == 302
    assert Session.objects.count() == 2


def test_same_time_in_a_different_track_is_allowed(organizer, event, track):
    other = Track.objects.create(event=event, name="Data")
    client = logged_in(organizer)
    url = reverse("web:session-create", args=[event.pk])
    client.post(url, session_payload(track))
    assert client.post(url, session_payload(other, title="Parallel")).status_code == 302


def test_speaker_cannot_be_double_booked_across_tracks(organizer, event, track, speaker):
    other = Track.objects.create(event=event, name="Data")
    client = logged_in(organizer)
    url = reverse("web:session-create", args=[event.pk])
    client.post(url, session_payload(track, speakers=[speaker.pk]))
    clash = client.post(url, session_payload(other, title="Same speaker", speakers=[speaker.pk]))
    assert clash.status_code == 200 and "Rina is already booked" in form_errors(clash)


def test_session_must_fit_inside_the_event_window(organizer, event, track):
    response = logged_in(organizer).post(
        reverse("web:session-create", args=[event.pk]),
        session_payload(track, start_time=dt(at(8)), end_time=dt(at(10))),
    )
    assert "must fall within the event's time window" in form_errors(response)
    bad_order = logged_in(organizer).post(
        reverse("web:session-create", args=[event.pk]),
        session_payload(track, start_time=dt(at(12)), end_time=dt(at(11))),
    )
    assert "End time must be after start time" in form_errors(bad_order)


def test_track_from_another_event_is_not_a_valid_choice(organizer, event, track):
    foreign_event = Event.objects.create(
        organizer=organizer, title="Other", venue_name="X", capacity=5, start_time=at(9), end_time=at(17)
    )
    foreign_track = Track.objects.create(event=foreign_event, name="Foreign")
    response = logged_in(organizer).post(reverse("web:session-create", args=[event.pk]), session_payload(foreign_track))
    assert response.status_code == 200 and "track" in response.context["form"].errors
    assert not Session.objects.exists()


def test_cannot_schedule_in_cancelled_event(organizer, event, track):
    Event.objects.filter(pk=event.pk).update(status=Event.Status.CANCELLED)
    response = logged_in(organizer).post(reverse("web:session-create", args=[event.pk]), session_payload(track))
    assert "cancelled event" in form_errors(response) and not Session.objects.exists()


def test_editing_a_session_does_not_conflict_with_itself(organizer, event, track):
    session = Session.objects.create(event=event, track=track, title="Talk", start_time=at(10), end_time=at(11))
    response = logged_in(organizer).post(
        reverse("web:session-edit", args=[session.pk]),
        session_payload(track, title="Renamed", start_time=dt(at(10, 15)), end_time=dt(at(11, 15))),
    )
    assert response.status_code == 302
    session.refresh_from_db()
    assert session.title == "Renamed" and session.start_time == at(10, 15)


def test_session_delete_and_foreign_edit_forbidden(organizer, other_organizer, event, track):
    session = Session.objects.create(event=event, track=track, title="Talk", start_time=at(10), end_time=at(11))
    assert logged_in(other_organizer).get(reverse("web:session-edit", args=[session.pk])).status_code == 403
    assert logged_in(organizer).post(reverse("web:session-delete", args=[session.pk])).status_code == 302
    assert not Session.objects.exists()


def test_lost_race_on_db_constraint_becomes_a_form_error(organizer, event, track):
    Session.objects.create(event=event, track=track, title="Talk", start_time=at(10), end_time=at(11))
    # Simulate another request winning the slot between validation and save:
    with mock.patch("apps.web.forms.find_track_conflict", return_value=None):
        response = logged_in(organizer).post(
            reverse("web:session-create", args=[event.pk]), session_payload(track, title="Racer")
        )
    assert response.status_code == 200
    assert "just taken by another session" in " ".join(response.context["form"].non_field_errors())
    assert Session.objects.count() == 1


# -- speakers & rendering -------------------------------------------------------------------


def test_speaker_create_duplicate_email_and_safe_redirect(organizer, speaker):
    client = logged_in(organizer)
    dup = client.post(reverse("web:speaker-create"), {"name": "Other", "email": "RINA@example.com"})
    assert "already exists" in form_errors(dup)
    url = reverse("web:speaker-create") + "?next=https://evil.example/"
    ok = client.post(url, {"name": "New", "email": "new@example.com"})
    assert ok.status_code == 302 and ok["Location"] == reverse("web:speaker-list")
    nxt = reverse("web:session-create", args=[1])
    ok2 = client.post(reverse("web:speaker-create") + f"?next={nxt}", {"name": "N2", "email": "n2@example.com"})
    assert ok2["Location"] == nxt


def test_detail_page_shows_tools_only_to_the_owner(organizer, attendee, event, track):
    url = reverse("web:event-detail", args=[event.pk])
    assert b"Organizer tools" in logged_in(organizer).get(url).content
    assert b"Organizer tools" not in logged_in(attendee).get(url).content
    assert b"Organizer tools" not in Client().get(url).content


def test_nav_shows_manage_link_for_organizers_only(organizer, attendee):
    assert b">My events<" in logged_in(organizer).get(reverse("web:event-list")).content
    assert b">My events<" not in logged_in(attendee).get(reverse("web:event-list")).content


def test_custom_error_pages(attendee):
    forbidden = logged_in(attendee).get(reverse("web:event-create"))
    assert forbidden.status_code == 403 and b"You can" in forbidden.content
    assert Client().get("/events/999999/").status_code == 404
