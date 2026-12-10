"""Populate the database with demo data so the UI and API can be explored right away.

    python manage.py seed_demo           # idempotent: safe to run repeatedly
    python manage.py seed_demo --reset   # wipe the demo data first, then re-create it
"""

from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from apps.events.models import Event, Session, Speaker, Track
from apps.registrations.models import Registration

User = get_user_model()

PASSWORD = "demo12345"
ORGANIZER = "organizer"
ATTENDEES = ["attendee1", "attendee2", "attendee3", "attendee4", "attendee5"]

SPEAKERS = [
    ("Rina Wijaya", "rina@example.com", "Staff Engineer", "Tokopedia", "Builds large-scale Django backends."),
    ("Budi Santoso", "budi@example.com", "ML Engineer", "Gojek", "Works on explainable ML and fraud detection."),
    ("Sari Dewi", "sari@example.com", "SRE", "Traveloka", "Kubernetes, observability and incident response."),
    ("Andi Pratama", "andi@example.com", "Security Researcher", "Independent", "Web security and DDoS mitigation."),
]


def day(offset, hour, minute=0):
    """A UTC datetime `offset` days from today at hour:minute."""
    base = timezone.now() + timedelta(days=offset)
    return base.replace(hour=hour, minute=minute, second=0, microsecond=0)


class Command(BaseCommand):
    help = "Create demo users, events, tracks, speakers, sessions and registrations."

    def add_arguments(self, parser):
        parser.add_argument("--reset", action="store_true", help="Delete existing demo data first.")

    @transaction.atomic
    def handle(self, *args, **options):
        if options["reset"]:
            self._reset()

        organizer = self._user(ORGANIZER, User.Role.ORGANIZER)
        attendees = [self._user(name, User.Role.ATTENDEE) for name in ATTENDEES]
        speakers = {s[1]: self._speaker(*s) for s in SPEAKERS}
        rina, budi, sari, andi = (speakers[e] for e in [s[1] for s in SPEAKERS])

        # 1. Flagship conference: two tracks, back-to-back sessions, plenty of seats.
        pycon = self._event(
            organizer, "PyCon Riau 2027", capacity=120, city="Pekanbaru",
            venue="Convention Hall Universitas Riau", address="Jl. HR Subrantas Km 12.5",
            coords=(0.4759, 101.3889), start=day(21, 8), end=day(21, 17),
            description="A one-day conference on Python, Django and data engineering.",
        )
        backend = self._track(pycon, "Backend", "Hall A")
        data = self._track(pycon, "Data & ML", "Hall B")
        self._session(pycon, backend, "Scaling Django with PostgreSQL", day(21, 9), day(21, 10), [rina])
        self._session(pycon, backend, "Race conditions and select_for_update", day(21, 10), day(21, 11), [rina])
        self._session(pycon, backend, "Designing REST APIs that last", day(21, 11, 30), day(21, 12, 30), [sari])
        self._session(pycon, data, "Explainable ML for DDoS detection", day(21, 9), day(21, 10), [budi, andi])
        self._session(pycon, data, "Feature engineering in practice", day(21, 10, 30), day(21, 11, 30), [budi])

        # 2. Capacity 1 and nobody registered: ideal for demonstrating "event full" and "duplicate".
        workshop = self._event(
            organizer, "Django Deep Dive Workshop", capacity=1, city="Pekanbaru",
            venue="Co-working Space Riau", address="Jl. Sudirman No. 10",
            coords=(0.5176, 101.4478), start=day(10, 9), end=day(10, 16),
            description="Hands-on workshop. Only one seat, so it is perfect for testing capacity.",
        )
        ws_track = self._track(workshop, "Main", "Room 1")
        self._session(workshop, ws_track, "ORM internals", day(10, 9), day(10, 12), [rina])

        # 3. Almost full: capacity 5 with 4 confirmed registrations.
        meetup = self._event(
            organizer, "Cloud Native Meetup", capacity=5, city="Jakarta",
            venue="Tech Hub Jakarta", address="Jl. Gatot Subroto Kav. 5",
            coords=(-6.2350, 106.8230), start=day(5, 18), end=day(5, 21),
            description="Evening meetup on Kubernetes and observability.",
        )
        mt_track = self._track(meetup, "Talks", "Main stage")
        self._session(meetup, mt_track, "Observability on a budget", day(5, 18, 30), day(5, 19, 30), [sari])
        for user in attendees[:4]:
            Registration.objects.get_or_create(event=meetup, user=user)

        # 4. Past event (visible only with "Include past").
        self._event(
            organizer, "DevFest Pekanbaru 2026", capacity=200, city="Pekanbaru",
            venue="Grand Ballroom", address="Jl. Jenderal Sudirman",
            coords=(0.5070, 101.4490), start=day(-30, 9), end=day(-30, 17), description="Last year's edition.",
        )

        # 5. Draft: hidden from the public list, visible to its organizer only.
        self._event(
            organizer, "Secret Launch (draft)", capacity=50, city="Bandung",
            venue="TBA", address="", start=day(60, 9), end=day(60, 12),
            description="Not published yet.", status=Event.Status.DRAFT,
        )

        self.stdout.write(self.style.SUCCESS("Demo data ready."))
        self.stdout.write(f"  Organizer : {ORGANIZER} / {PASSWORD}")
        self.stdout.write(f"  Attendees : {', '.join(ATTENDEES)} / {PASSWORD}")
        self.stdout.write("  Tip       : attendee5 has no registrations, use it to try registering.")

    # -- helpers ---------------------------------------------------------------------------

    def _reset(self):
        Event.objects.filter(organizer__username=ORGANIZER).delete()
        Speaker.objects.filter(email__in=[s[1] for s in SPEAKERS]).delete()
        User.objects.filter(username__in=[ORGANIZER, *ATTENDEES]).delete()
        self.stdout.write("Existing demo data removed.")

    def _user(self, username, role):
        user, created = User.objects.get_or_create(
            username=username, defaults={"email": f"{username}@example.com", "role": role}
        )
        if created:
            user.set_password(PASSWORD)
            user.save()
        return user

    def _speaker(self, name, email, title, company, bio):
        speaker, _ = Speaker.objects.get_or_create(
            email=email, defaults={"name": name, "company": company, "bio": f"{title}. {bio}"}
        )
        return speaker

    def _event(self, organizer, title, *, capacity, city, venue, address, start, end,
               description, status=Event.Status.PUBLISHED, coords=(None, None)):
        latitude, longitude = coords
        event, created = Event.objects.get_or_create(
            organizer=organizer, title=title,
            defaults={
                "capacity": capacity, "city": city, "venue_name": venue, "venue_address": address,
                "latitude": latitude, "longitude": longitude,
                "start_time": start, "end_time": end, "description": description, "status": status,
            },
        )
        # Demo data seeded before coordinates existed gets its pins too.
        if not created and event.latitude is None and latitude is not None:
            event.latitude, event.longitude = latitude, longitude
            event.save(update_fields=["latitude", "longitude", "updated_at"])
        return event

    def _track(self, event, name, room):
        track, _ = Track.objects.get_or_create(event=event, name=name, defaults={"room": room})
        return track

    def _session(self, event, track, title, start, end, speakers):
        session, created = Session.objects.get_or_create(
            event=event, track=track, title=title, defaults={"start_time": start, "end_time": end}
        )
        if created:
            session.speakers.set(speakers)
        return session
