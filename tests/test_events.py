import pytest

from apps.events.models import Event
from apps.registrations.models import Registration

from .conftest import at, client_for

pytestmark = pytest.mark.django_db

EVENTS = "/api/v1/events/"


def event_payload(**over):
    data = {
        "title": "DjangoCon", "description": "x", "venue_name": "Hall B", "city": "Jakarta",
        "capacity": 50, "start_time": at(9).isoformat(), "end_time": at(17).isoformat(),
    }
    data.update(over)
    return data


# ---- events ----
def test_anonymous_can_list_published_but_not_drafts(anon, event, organizer):
    Event.objects.create(title="Secret", venue_name="v", capacity=5, start_time=at(9),
                         end_time=at(10), organizer=organizer, status="draft")
    res = anon.get(EVENTS)
    assert res.status_code == 200
    assert [e["title"] for e in res.data["results"]] == ["PyCon Test"]


def test_draft_visible_to_owner_only(event, organizer, att_client, org_client, other_organizer):
    event.status = "draft"
    event.save()
    assert org_client.get(f"{EVENTS}{event.pk}/").status_code == 200
    assert att_client.get(f"{EVENTS}{event.pk}/").status_code == 404
    assert client_for(other_organizer).get(f"{EVENTS}{event.pk}/").status_code == 404


def test_attendee_cannot_create_event(att_client):
    assert att_client.post(EVENTS, event_payload(), format="json").status_code == 403


def test_anonymous_cannot_create_event(anon):
    assert anon.post(EVENTS, event_payload(), format="json").status_code == 401


def test_organizer_creates_event_and_is_owner(org_client, organizer):
    res = org_client.post(EVENTS, event_payload(), format="json")
    assert res.status_code == 201
    assert res.data["organizer"] == organizer.pk
    assert res.data["registered_count"] == 0 and res.data["available_seats"] == 50


def test_event_end_before_start_rejected(org_client):
    bad = event_payload(start_time=at(12).isoformat(), end_time=at(10).isoformat())
    res = org_client.post(EVENTS, bad, format="json")
    assert res.status_code == 400 and "end_time" in res.data


@pytest.mark.parametrize("capacity", [0, -5])
def test_event_capacity_must_be_positive(org_client, capacity):
    assert org_client.post(EVENTS, event_payload(capacity=capacity), format="json").status_code == 400


def test_other_organizer_cannot_modify_event(event, other_organizer):
    other = client_for(other_organizer)
    assert other.patch(f"{EVENTS}{event.pk}/", {"title": "hijack"}, format="json").status_code == 403
    assert other.delete(f"{EVENTS}{event.pk}/").status_code == 403


def test_staff_can_modify_any_event(event, staff):
    assert client_for(staff).patch(f"{EVENTS}{event.pk}/", {"title": "ok"}, format="json").status_code == 200


def test_owner_can_update_and_delete(event, org_client):
    assert org_client.patch(f"{EVENTS}{event.pk}/", {"title": "Renamed"}, format="json").data["title"] == "Renamed"
    assert org_client.delete(f"{EVENTS}{event.pk}/").status_code == 204


def test_cannot_lower_capacity_below_confirmed_registrations(event, org_client, attendee, attendee2):
    Registration.objects.create(event=event, user=attendee)
    Registration.objects.create(event=event, user=attendee2)
    res = org_client.patch(f"{EVENTS}{event.pk}/", {"capacity": 1}, format="json")
    assert res.status_code == 400 and "capacity" in res.data
    assert org_client.patch(f"{EVENTS}{event.pk}/", {"capacity": 2}, format="json").status_code == 200


def test_seat_counts_ignore_cancelled(event, attendee, attendee2, anon):
    Registration.objects.create(event=event, user=attendee)
    Registration.objects.create(event=event, user=attendee2, status="cancelled")
    data = anon.get(f"{EVENTS}{event.pk}/").data
    assert data["registered_count"] == 1 and data["available_seats"] == 1


def test_filter_and_search(anon, event, organizer):
    Event.objects.create(title="Go Meetup", venue_name="Cafe", city="Bandung", capacity=5,
                         start_time=at(9), end_time=at(10), organizer=organizer)
    assert anon.get(EVENTS, {"city": "bandung"}).data["count"] == 1
    assert anon.get(EVENTS, {"search": "PyCon"}).data["count"] == 1
    assert anon.get(EVENTS, {"venue": "hall"}).data["count"] == 1
    assert anon.get(EVENTS, {"ordering": "-capacity"}).data["results"][0]["title"] == "Go Meetup"


def test_default_ordering_is_chronological_and_stable(anon, organizer):
    for i, hour in enumerate((15, 9, 12)):
        Event.objects.create(title=f"E{i}", venue_name="v", capacity=5, start_time=at(hour),
                             end_time=at(hour + 1), organizer=organizer)
    assert [e["title"] for e in anon.get(EVENTS).data["results"]] == ["E1", "E2", "E0"]


def test_event_list_query_count_is_constant(anon, event, organizer, django_assert_max_num_queries):
    for i in range(10):
        Event.objects.create(title=f"E{i}", venue_name="v", capacity=5, start_time=at(9),
                             end_time=at(10), organizer=organizer)
    with django_assert_max_num_queries(4):  # count + page + (no N+1 per event)
        anon.get(EVENTS)


# ---- tracks ----
def test_owner_creates_track(org_client, event):
    res = org_client.post("/api/v1/tracks/", {"event": event.pk, "name": "AI", "room": "R3"}, format="json")
    assert res.status_code == 201


def test_other_organizer_cannot_add_track(event, other_organizer):
    res = client_for(other_organizer).post("/api/v1/tracks/", {"event": event.pk, "name": "AI"}, format="json")
    assert res.status_code == 400 and "event" in res.data


def test_duplicate_track_name_rejected_case_insensitively(org_client, event, track_a):
    res = org_client.post("/api/v1/tracks/", {"event": event.pk, "name": "backend"}, format="json")
    assert res.status_code == 400 and "name" in res.data


def test_same_track_name_allowed_in_other_event(org_client, track_a, organizer):
    other = Event.objects.create(title="E2", venue_name="v", capacity=5, start_time=at(9),
                                 end_time=at(10), organizer=organizer)
    assert org_client.post("/api/v1/tracks/", {"event": other.pk, "name": "Backend"}, format="json").status_code == 201


def test_track_cannot_move_between_events(org_client, track_a, organizer):
    other = Event.objects.create(title="E2", venue_name="v", capacity=5, start_time=at(9),
                                 end_time=at(10), organizer=organizer)
    res = org_client.patch(f"/api/v1/tracks/{track_a.pk}/", {"event": other.pk}, format="json")
    assert res.status_code == 400


def test_track_filter_by_event(anon, track_a, track_b):
    assert anon.get("/api/v1/tracks/", {"event": track_a.event_id}).data["count"] == 2


def test_track_of_draft_event_hidden(anon, event, track_a):
    event.status = "draft"
    event.save()
    assert anon.get("/api/v1/tracks/").data["count"] == 0


# ---- speakers ----
def test_speaker_crud_permissions(org_client, att_client, anon):
    body = {"name": "Grace Hopper", "email": "grace@example.com", "company": "Navy"}
    assert att_client.post("/api/v1/speakers/", body, format="json").status_code == 403
    created = org_client.post("/api/v1/speakers/", body, format="json")
    assert created.status_code == 201
    assert anon.get(f"/api/v1/speakers/{created.data['id']}/").status_code == 200
    assert org_client.post("/api/v1/speakers/", body, format="json").status_code == 400  # duplicate email


def test_speaker_search(anon, speaker, speaker2):
    assert anon.get("/api/v1/speakers/", {"search": "turing"}).data["count"] == 1


def test_cannot_shrink_event_window_past_scheduled_sessions(org_client, event, track_a):
    from apps.events.models import Session

    Session.objects.create(event=event, track=track_a, title="Keynote", start_time=at(10), end_time=at(11))
    url = f"{EVENTS}{event.pk}/"

    def patch(start, end):
        body = {"start_time": start.isoformat(), "end_time": end.isoformat()}
        return org_client.patch(url, body, format="json")

    res = patch(at(10, 30), at(18))
    assert res.status_code == 400 and "Keynote" in str(res.data["start_time"])
    assert patch(at(9), at(10, 30)).status_code == 400
    # widening the window, or shrinking it while still containing every session, is fine
    assert patch(at(8), at(20)).status_code == 200
    assert patch(at(10), at(11)).status_code == 200
