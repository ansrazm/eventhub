from .models import Track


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
