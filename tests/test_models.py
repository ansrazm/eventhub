"""Database-level guarantees (these must hold even if the API validation is bypassed)."""
import pytest
from django.db import IntegrityError, transaction

from apps.events.models import Event, Session
from apps.registrations.models import Registration

from .conftest import at

pytestmark = pytest.mark.django_db


def test_event_end_must_be_after_start(organizer):
    with pytest.raises(IntegrityError), transaction.atomic():
        Event.objects.create(title="x", venue_name="v", capacity=1, start_time=at(10),
                             end_time=at(9), organizer=organizer)


def test_event_capacity_must_be_positive(organizer):
    with pytest.raises(IntegrityError), transaction.atomic():
        Event.objects.create(title="x", venue_name="v", capacity=0, start_time=at(9),
                             end_time=at(10), organizer=organizer)


def test_session_overlap_in_same_track_blocked_by_database(event, track_a):
    Session.objects.create(event=event, track=track_a, title="S1", start_time=at(10), end_time=at(11))
    with pytest.raises(IntegrityError), transaction.atomic():
        Session.objects.create(event=event, track=track_a, title="S2", start_time=at(10, 30), end_time=at(11, 30))


def test_back_to_back_sessions_allowed(event, track_a):
    Session.objects.create(event=event, track=track_a, title="S1", start_time=at(10), end_time=at(11))
    Session.objects.create(event=event, track=track_a, title="S2", start_time=at(11), end_time=at(12))
    assert track_a.sessions.count() == 2


def test_same_time_in_different_tracks_allowed(event, track_a, track_b):
    Session.objects.create(event=event, track=track_a, title="S1", start_time=at(10), end_time=at(11))
    Session.objects.create(event=event, track=track_b, title="S2", start_time=at(10), end_time=at(11))


def test_duplicate_registration_blocked_by_database(event, attendee):
    Registration.objects.create(event=event, user=attendee)
    with pytest.raises(IntegrityError), transaction.atomic():
        Registration.objects.create(event=event, user=attendee)


def test_session_clean_rejects_bad_times_and_foreign_track(event, track_a, organizer):
    from django.core.exceptions import ValidationError

    other = Event.objects.create(title="E2", venue_name="v", capacity=5, start_time=at(9),
                                 end_time=at(18), organizer=organizer)
    bad = Session(event=other, track=track_a, title="x", start_time=at(11), end_time=at(10))
    with pytest.raises(ValidationError) as exc:
        bad.clean()
    assert {"end_time", "track"} <= set(exc.value.message_dict)


def test_string_representations(event, track_a, speaker, attendee):
    s = Session.objects.create(event=event, track=track_a, title="Talk", start_time=at(10), end_time=at(11))
    reg = Registration.objects.create(event=event, user=attendee)
    assert "PyCon Test" in str(track_a) and str(s) == "Talk" and str(speaker) == "Ada Lovelace"
    assert "attendee" in str(reg) and str(event) == "PyCon Test" and str(attendee) == "attendee"
