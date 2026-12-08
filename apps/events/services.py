"""Scheduling rules shared by serializers (and later by tests)."""
from django.db.models import Q, QuerySet

from .models import Session


def _overlapping(qs: QuerySet, start, end, exclude_pk=None) -> QuerySet:
    # Half-open intervals [start, end): back-to-back sessions do NOT overlap.
    qs = qs.filter(start_time__lt=end, end_time__gt=start)
    if exclude_pk:
        qs = qs.exclude(pk=exclude_pk)
    return qs


def find_track_conflict(track, start, end, exclude_pk=None):
    return _overlapping(Session.objects.filter(track=track), start, end, exclude_pk).first()


def find_speaker_conflicts(speakers, start, end, exclude_pk=None):
    """Return {speaker: conflicting_session} for speakers already booked in that slot."""
    conflicts = {}
    for speaker in speakers:
        clash = _overlapping(speaker.sessions.all(), start, end, exclude_pk).first()
        if clash:
            conflicts[speaker] = clash
    return conflicts


def sessions_outside_window(event, start, end) -> QuerySet:
    """Sessions of `event` that would fall outside the proposed [start, end] window."""
    return event.sessions.filter(Q(start_time__lt=start) | Q(end_time__gt=end))
