"""Event coordinates (model, API, form) and the pins on the events page."""

from datetime import UTC, datetime
from decimal import Decimal

import pytest
from django.core.management import call_command
from django.db import IntegrityError
from django.urls import reverse
from rest_framework.test import APIClient

from apps.events.models import Event
from apps.web.forms import EventForm
from apps.web.templatetags.web_extras import map_embed_url

pytestmark = pytest.mark.django_db

PLACE = {"latitude": Decimal("0.5"), "longitude": Decimal("101.4")}


def make_event(organizer, title="Mapped", **extra):
    data = {
        "venue_name": "Hall A", "city": "Pekanbaru", "capacity": 10, "status": Event.Status.PUBLISHED,
        "start_time": datetime(2027, 1, 5, 9, tzinfo=UTC), "end_time": datetime(2027, 1, 5, 17, tzinfo=UTC),
    }
    data.update(extra)
    return Event.objects.create(organizer=organizer, title=title, **data)


def form_data(**extra):
    return {
        "title": "T", "venue_name": "V", "capacity": 5, "status": "published",
        "start_time": "2027-01-05T09:00", "end_time": "2027-01-05T17:00", **extra,
    }


def points(client, **params):
    return client.get(reverse("web:event-list"), params).context["map_points"]


def test_database_rejects_half_a_coordinate(organizer):
    with pytest.raises(IntegrityError):
        make_event(organizer, latitude=Decimal("0.5"))


def test_form_rounds_the_long_decimals_map_apps_copy():
    form = EventForm(form_data(latitude="0.48091774321", longitude="101.42405661234"))
    assert form.is_valid(), form.errors
    assert form.cleaned_data["latitude"] == Decimal("0.480918")
    assert form.cleaned_data["longitude"] == Decimal("101.424057")


@pytest.mark.parametrize("extra, field", [
    ({"latitude": "0.5"}, "longitude"),
    ({"longitude": "101.4"}, "latitude"),
    ({"latitude": "91", "longitude": "101.4"}, "latitude"),
])
def test_form_rejects_incomplete_or_out_of_range_coordinates(extra, field):
    form = EventForm(form_data(**extra))
    assert not form.is_valid() and field in form.errors


def test_api_requires_both_coordinates(organizer):
    api = APIClient()
    api.force_authenticate(organizer)
    url = f"/api/v1/events/{make_event(organizer).pk}/"
    assert api.patch(url, {"latitude": "0.5"}, format="json").status_code == 400
    ok = api.patch(url, {"latitude": "0.5", "longitude": "101.4"}, format="json")
    assert ok.status_code == 200 and ok.data["longitude"] == "101.400000"


def test_map_lists_only_visible_events_with_coordinates_matching_the_filters(client, organizer):
    make_event(organizer, "Here", **PLACE)
    make_event(organizer, "There", city="Jakarta", **PLACE)
    make_event(organizer, "Hidden", status=Event.Status.DRAFT, **PLACE)
    make_event(organizer, "No pin")
    assert [p["title"] for p in points(client, city="Pekanbaru")] == ["Here"]


def test_map_covers_every_page(client, organizer):
    for i in range(11):
        make_event(organizer, f"E{i}", **PLACE)
    assert len(points(client)) == 11


def test_map_assets_load_only_when_there_are_pins(client, organizer):
    assert b"leaflet.js" not in client.get("/").content
    make_event(organizer, **PLACE)
    assert b"leaflet.js" in client.get("/").content


def test_detail_embed_uses_exact_coordinates(organizer):
    event = make_event(organizer, venue_name="TBA", **PLACE)
    assert "q=0.5%2C101.4" in map_embed_url(event)


def test_reseeding_adds_pins_to_older_demo_events():
    call_command("seed_demo")
    Event.objects.update(latitude=None, longitude=None)
    call_command("seed_demo")
    assert Event.objects.filter(latitude__isnull=False).count() == 4
