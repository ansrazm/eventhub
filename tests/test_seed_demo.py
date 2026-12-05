import pytest
from django.core.management import call_command

from apps.events.models import Event, Session
from apps.registrations.models import Registration

pytestmark = pytest.mark.django_db


def test_seed_demo_creates_data_and_is_idempotent():
    call_command("seed_demo")
    counts = (Event.objects.count(), Session.objects.count(), Registration.objects.count())
    assert counts == (5, 7, 4)

    call_command("seed_demo")  # second run must not duplicate anything
    assert (Event.objects.count(), Session.objects.count(), Registration.objects.count()) == counts


def test_seed_demo_reset_rebuilds():
    call_command("seed_demo")
    call_command("seed_demo", "--reset")
    assert Event.objects.count() == 5
    assert Event.objects.filter(status=Event.Status.DRAFT).count() == 1
