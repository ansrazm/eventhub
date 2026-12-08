"""Search suggestions (typeahead), the city auto-submit hook and the sticky header."""

import pytest
from django.test import Client
from django.urls import reverse

from apps.events.models import Event

from .conftest import at

pytestmark = pytest.mark.django_db

URL = "/events/suggest/"


def make_event(organizer, **overrides):
    data = {
        "organizer": organizer, "title": "Cloud Native Meetup", "venue_name": "Tech Hub", "city": "Jakarta",
        "capacity": 10, "start_time": at(9), "end_time": at(17), "status": Event.Status.PUBLISHED,
    }
    data.update(overrides)
    return Event.objects.create(**data)


def suggest(client, **params):
    response = client.get(URL, params)
    assert response.status_code == 200
    return response.json()


def test_suggestions_match_the_list_search(client, organizer):
    make_event(organizer)
    make_event(organizer, title="Django Workshop", venue_name="Co-working", city="Pekanbaru")
    data = suggest(client, q="cloud")
    assert [r["title"] for r in data["results"]] == ["Cloud Native Meetup"]
    assert data["total"] == 1 and data["q"] == "cloud"


def test_search_also_matches_the_city(client, organizer):
    make_event(organizer, title="Meetup A", venue_name="Hall", city="Pekanbaru")
    make_event(organizer, title="Meetup B", venue_name="Hall", city="Jakarta")
    assert [r["title"] for r in suggest(client, q="Pekan")["results"]] == ["Meetup A"]
    page = client.get("/", {"q": "pekan"})
    assert [e.title for e in page.context["page"].object_list] == ["Meetup A"]


def test_suggestion_shape(client, organizer):
    event = make_event(organizer)
    (result,) = suggest(client, q="cloud")["results"]
    assert result["url"] == reverse("web:event-detail", args=[event.pk])
    assert result["place"] == "Jakarta"
    assert result["date"] == at(9).strftime("%a, %d %b %Y")


def test_short_queries_return_nothing(client, organizer):
    make_event(organizer)
    assert suggest(client, q="c") == {"q": "c", "total": 0, "results": []}
    assert suggest(client)["results"] == []


def test_city_and_tab_filters_apply(client, organizer):
    make_event(organizer, title="Python A", city="Jakarta")
    make_event(organizer, title="Python B", city="Pekanbaru")
    assert [r["title"] for r in suggest(client, q="python", city="Pekanbaru")["results"]] == ["Python B"]
    assert suggest(client, q="python", when="today")["results"] == []  # both start tomorrow


def test_limit_and_total(client, organizer):
    for i in range(7):
        make_event(organizer, title=f"Python {i}")
    data = suggest(client, q="python")
    assert len(data["results"]) == 5 and data["total"] == 7


def test_drafts_are_hidden_from_others_but_shown_to_their_owner(client, organizer, attendee):
    make_event(organizer, title="Secret Python", status=Event.Status.DRAFT)
    assert suggest(client, q="secret")["results"] == []
    other = Client()
    other.force_login(attendee)
    assert suggest(other, q="secret")["results"] == []
    owner = Client()
    owner.force_login(organizer)
    assert [r["title"] for r in suggest(owner, q="secret")["results"]] == ["Secret Python"]


def test_overlong_query_is_truncated_and_post_is_rejected(client, organizer):
    assert len(suggest(client, q="x" * 500)["q"]) == 100
    assert client.post(URL).status_code == 405


def test_suggestions_are_not_cached(client):
    assert "no-cache" in client.get(URL, {"q": "ab"})["Cache-Control"]


def test_list_page_wires_the_search_and_city_filters(client):
    html = client.get("/").content.decode()
    assert f'data-suggest-url="{URL}"' in html
    assert "web/js/event-search.js" in html
    assert 'aria-label="City"' in html and 'role="search"' in html


def test_header_is_sticky_on_every_page(client, event):
    for path in ("/", f"/events/{event.pk}/", "/login/"):
        assert '<header class="sticky top-0' in client.get(path).content.decode()
