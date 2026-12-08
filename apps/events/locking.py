from .models import Speaker, Track


def lock_tracks(track_ids):
    """Take row locks on tracks (always in id order) for the rest of the current transaction.

    Two concurrent inserts into the same track slot would otherwise each wait for the other's
    uncommitted row inside the exclusion constraint check, and PostgreSQL resolves that by
    aborting one of them with "deadlock detected" (a 500). With the track locked, writers for
    a track queue up instead; the loser then hits the constraint cleanly and gets a 409.
    """
    ids = sorted({pk for pk in track_ids if pk})
    if ids:
        list(Track.objects.select_for_update().filter(pk__in=ids).order_by("pk").values_list("pk", flat=True))


def lock_speakers(speakers):
    """Row-lock speakers (in id order) until the transaction ends.

    Speaker double-booking has no database constraint, so writers sharing a speaker must queue up
    and re-check for conflicts after getting the lock. Call after `lock_tracks` (same order everywhere).
    """
    ids = sorted({speaker.pk for speaker in speakers})
    if ids:
        list(Speaker.objects.select_for_update(no_key=True).filter(pk__in=ids).order_by("pk").values_list("pk"))
