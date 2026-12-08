"""Real-thread race tests. They need real commits, hence transaction=True."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from django.db import connections

from apps.events import serializers
from apps.events.models import Event, Session, Speaker, Track
from apps.registrations import services
from apps.registrations.exceptions import EventFull
from apps.registrations.models import Registration
from apps.web import forms

from .conftest import at, client_for, make_user

pytestmark = pytest.mark.django_db(transaction=True)


def _in_thread(fn):
    try:
        return fn()
    finally:
        connections.close_all()


def test_last_seat_race_never_overbooks(organizer):
    event = Event.objects.create(title="Race", venue_name="v", capacity=3, start_time=at(9),
                                 end_time=at(18), organizer=organizer)
    users = [make_user(f"racer{i}") for i in range(12)]

    def attempt(user):
        try:
            services.register_user(event.pk, user)
            return "ok"
        except EventFull:
            return "full"

    with ThreadPoolExecutor(max_workers=12) as pool:
        results = list(pool.map(lambda u: _in_thread(lambda: attempt(u)), users))

    assert results.count("ok") == 3 and results.count("full") == 9
    assert Registration.objects.filter(event=event, status="confirmed").count() == 3


def test_same_user_double_submit_creates_single_registration(organizer, attendee):
    event = Event.objects.create(title="Dup", venue_name="v", capacity=10, start_time=at(9),
                                 end_time=at(18), organizer=organizer)

    def attempt():
        try:
            services.register_user(event.pk, attendee)
            return "ok"
        except Exception as exc:  # AlreadyRegistered
            return type(exc).__name__

    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(lambda _: _in_thread(attempt), range(6)))

    assert results.count("ok") == 1
    assert Registration.objects.filter(event=event, user=attendee).count() == 1


def test_concurrent_session_booking_one_winner_rest_409(organizer):
    from apps.events.models import Track

    event = Event.objects.create(title="Sched", venue_name="v", capacity=5, start_time=at(9),
                                 end_time=at(18), organizer=organizer)
    track = Track.objects.create(event=event, name="T")
    payload = {"event": event.pk, "track": track.pk, "title": "Slot",
               "start_time": at(10).isoformat(), "end_time": at(11).isoformat()}

    def attempt():
        return client_for(organizer).post("/api/v1/sessions/", payload, format="json").status_code

    with ThreadPoolExecutor(max_workers=6) as pool:
        codes = list(pool.map(lambda _: _in_thread(attempt), range(6)))

    assert codes.count(201) == 1 and codes.count(409) == 5, codes
    assert Session.objects.filter(track=track).count() == 1


def test_session_writes_queue_behind_a_track_lock(organizer):
    """Deterministic proof of serialization: a writer waits while another holds the track lock."""
    import threading

    from django.db import transaction

    from apps.events.models import Track

    event = Event.objects.create(title="Lock", venue_name="v", capacity=5, start_time=at(9),
                                 end_time=at(18), organizer=organizer)
    track = Track.objects.create(event=event, name="T")
    payload = {"event": event.pk, "track": track.pk, "title": "Slot",
               "start_time": at(10).isoformat(), "end_time": at(11).isoformat()}
    done = threading.Event()
    result = {}

    def writer():
        result["code"] = _in_thread(
            lambda: client_for(organizer).post("/api/v1/sessions/", payload, format="json").status_code
        )
        done.set()

    with transaction.atomic():
        # NO KEY UPDATE does not conflict with the FK check an insert does on its own, so only
        # the explicit track lock in the write path can make the writer wait.
        Track.objects.select_for_update(no_key=True).get(pk=track.pk)
        thread = threading.Thread(target=writer)
        thread.start()
        assert not done.wait(1.0), "writer should be blocked by the track lock"
    thread.join(timeout=10)
    assert result["code"] == 201


def test_same_speaker_race_across_tracks_books_once(organizer, monkeypatch):
    event = Event.objects.create(title="Spk", venue_name="v", capacity=10, start_time=at(9),
                                 end_time=at(18), organizer=organizer)
    tracks = [Track.objects.create(event=event, name=name) for name in ("A", "B")]
    speaker = Speaker.objects.create(name="Rina", email="rina@example.com")
    # Hold both requests right after validation, so both have seen a free speaker.
    barrier = Barrier(2, timeout=10)
    real = serializers.find_speaker_conflicts

    def check_then_wait(*args):
        result = real(*args)
        barrier.wait()
        return result

    monkeypatch.setattr(serializers, "find_speaker_conflicts", check_then_wait)

    def attempt(track):
        payload = {"event": event.pk, "track": track.pk, "title": track.name, "speakers": [speaker.pk],
                   "start_time": at(10).isoformat(), "end_time": at(11).isoformat()}
        return client_for(organizer).post("/api/v1/sessions/", payload, format="json").status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda t: _in_thread(lambda: attempt(t)), tracks))

    assert sorted(results) == [201, 409]
    assert Session.objects.filter(speakers=speaker).count() == 1


def test_web_form_rechecks_speaker_under_lock(client, organizer, monkeypatch):
    event = Event.objects.create(title="Web", venue_name="v", capacity=10, start_time=at(9),
                                 end_time=at(18), organizer=organizer)
    first, second = [Track.objects.create(event=event, name=name) for name in ("A", "B")]
    speaker = Speaker.objects.create(name="Rina", email="rina@example.com")
    Session.objects.create(event=event, track=first, title="Taken", start_time=at(10),
                           end_time=at(11)).speakers.add(speaker)
    # Simulate a form that validated before the other booking was committed.
    monkeypatch.setattr(forms, "find_speaker_conflicts", lambda *args: {})
    client.force_login(organizer)

    response = client.post(f"/events/{event.pk}/sessions/new/", {
        "track": second.pk, "title": "Late", "speakers": [speaker.pk],
        "start_time": at(10).strftime("%Y-%m-%dT%H:%M"), "end_time": at(11).strftime("%Y-%m-%dT%H:%M"),
    })

    assert "just booked" in response.content.decode()
    assert not Session.objects.filter(title="Late").exists()
