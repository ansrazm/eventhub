import pytest

from apps.events.models import Event, Session, Track

from .conftest import at, client_for

pytestmark = pytest.mark.django_db

SESSIONS = "/api/v1/sessions/"


def body(event, track, start, end, **over):
    data = {"event": event.pk, "track": track.pk, "title": "Talk",
            "start_time": start.isoformat(), "end_time": end.isoformat()}
    data.update(over)
    return data


def test_create_session_with_speakers(org_client, event, track_a, speaker, speaker2):
    payload = body(event, track_a, at(10), at(11), speakers=[speaker.pk, speaker2.pk])
    res = org_client.post(SESSIONS, payload, format="json")
    assert res.status_code == 201
    assert {s["name"] for s in res.data["speakers_detail"]} == {"Ada Lovelace", "Alan Turing"}


def test_overlap_in_same_track_returns_409_with_clear_message(org_client, event, track_a):
    org_client.post(SESSIONS, body(event, track_a, at(10), at(11), title="First"), format="json")
    res = org_client.post(SESSIONS, body(event, track_a, at(10, 30), at(11, 30)), format="json")
    assert res.status_code == 409
    assert "First" in str(res.data["track"])


@pytest.mark.parametrize("start,end", [((9, 0), (10, 30)), ((10, 15), (10, 45)), ((9, 30), (12, 0))])
def test_every_overlap_shape_is_rejected(org_client, event, track_a, start, end):
    org_client.post(SESSIONS, body(event, track_a, at(10), at(11)), format="json")
    assert org_client.post(SESSIONS, body(event, track_a, at(*start), at(*end)), format="json").status_code == 409


def test_back_to_back_is_allowed(org_client, event, track_a):
    org_client.post(SESSIONS, body(event, track_a, at(10), at(11)), format="json")
    assert org_client.post(SESSIONS, body(event, track_a, at(11), at(12)), format="json").status_code == 201


def test_parallel_sessions_in_different_tracks_allowed(org_client, event, track_a, track_b):
    org_client.post(SESSIONS, body(event, track_a, at(10), at(11)), format="json")
    assert org_client.post(SESSIONS, body(event, track_b, at(10), at(11)), format="json").status_code == 201


def test_speaker_cannot_be_double_booked_across_tracks(org_client, event, track_a, track_b, speaker):
    org_client.post(SESSIONS, body(event, track_a, at(10), at(11), speakers=[speaker.pk]), format="json")
    res = org_client.post(SESSIONS, body(event, track_b, at(10, 30), at(11, 30), speakers=[speaker.pk]), format="json")
    assert res.status_code == 409 and "Ada Lovelace" in str(res.data["speakers"])


def test_session_end_before_start_rejected(org_client, event, track_a):
    res = org_client.post(SESSIONS, body(event, track_a, at(11), at(10)), format="json")
    assert res.status_code == 400 and "end_time" in res.data


def test_session_must_fit_inside_event_window(org_client, event, track_a):
    assert org_client.post(SESSIONS, body(event, track_a, at(8), at(10)), format="json").status_code == 400
    assert org_client.post(SESSIONS, body(event, track_a, at(17), at(19)), format="json").status_code == 400


def test_track_must_belong_to_event(org_client, event, organizer):
    other = Event.objects.create(title="E2", venue_name="v", capacity=5, start_time=at(9),
                                 end_time=at(18), organizer=organizer)
    foreign = Track.objects.create(event=other, name="X")
    res = org_client.post(SESSIONS, body(event, foreign, at(10), at(11)), format="json")
    assert res.status_code == 400 and "track" in res.data


def test_other_organizer_cannot_schedule_in_foreign_event(event, track_a, other_organizer):
    res = client_for(other_organizer).post(SESSIONS, body(event, track_a, at(10), at(11)), format="json")
    assert res.status_code == 400 and "event" in res.data


def test_cannot_schedule_in_cancelled_event(org_client, event, track_a):
    event.status = "cancelled"
    event.save()
    assert org_client.post(SESSIONS, body(event, track_a, at(10), at(11)), format="json").status_code == 400


def test_patch_does_not_conflict_with_itself(org_client, event, track_a):
    sid = org_client.post(SESSIONS, body(event, track_a, at(10), at(11)), format="json").data["id"]
    res = org_client.patch(f"{SESSIONS}{sid}/", {"title": "Renamed"}, format="json")
    assert res.status_code == 200 and res.data["title"] == "Renamed"


def test_update_into_occupied_slot_is_409(org_client, event, track_a):
    org_client.post(SESSIONS, body(event, track_a, at(10), at(11)), format="json")
    sid = org_client.post(SESSIONS, body(event, track_a, at(12), at(13)), format="json").data["id"]
    move = {"start_time": at(10, 30).isoformat(), "end_time": at(11, 30).isoformat()}
    res = org_client.patch(f"{SESSIONS}{sid}/", move, format="json")
    assert res.status_code == 409


def test_patch_speakers_checks_their_existing_time_slot(org_client, event, track_a, track_b, speaker):
    org_client.post(SESSIONS, body(event, track_a, at(10), at(11), speakers=[speaker.pk]), format="json")
    sid = org_client.post(SESSIONS, body(event, track_b, at(10), at(11)), format="json").data["id"]
    assert org_client.patch(f"{SESSIONS}{sid}/", {"speakers": [speaker.pk]}, format="json").status_code == 409


def test_session_cannot_move_to_other_event(org_client, event, track_a, organizer):
    sid = org_client.post(SESSIONS, body(event, track_a, at(10), at(11)), format="json").data["id"]
    other = Event.objects.create(title="E2", venue_name="v", capacity=5, start_time=at(9),
                                 end_time=at(18), organizer=organizer)
    assert org_client.patch(f"{SESSIONS}{sid}/", {"event": other.pk}, format="json").status_code == 400


def test_attendee_cannot_create_but_can_read(att_client, org_client, event, track_a):
    assert att_client.post(SESSIONS, body(event, track_a, at(10), at(11)), format="json").status_code == 403
    org_client.post(SESSIONS, body(event, track_a, at(10), at(11)), format="json")
    assert att_client.get(SESSIONS).data["count"] == 1


def test_filters(anon, event, track_a, track_b, speaker):
    s1 = Session.objects.create(event=event, track=track_a, title="Django ORM", start_time=at(10), end_time=at(11))
    s1.speakers.add(speaker)
    Session.objects.create(event=event, track=track_b, title="React", start_time=at(13), end_time=at(14))
    assert anon.get(SESSIONS, {"track": track_a.pk}).data["count"] == 1
    assert anon.get(SESSIONS, {"speaker": speaker.pk}).data["count"] == 1
    assert anon.get(SESSIONS, {"search": "react"}).data["count"] == 1
    assert anon.get(SESSIONS, {"start_after": at(12).isoformat()}).data["count"] == 1
