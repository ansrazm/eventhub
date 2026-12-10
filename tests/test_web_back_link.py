"""The event page's back link returns to where the visitor came from (filtered list, My registrations...)."""

from urllib.parse import quote

import pytest
from django.test import Client
from django.urls import reverse

from apps.events.models import Event
from apps.registrations.models import Registration

from .conftest import at

pytestmark = pytest.mark.django_db


def logged_in(user):
    client = Client()
    client.force_login(user)
    return client


@pytest.fixture
def listed(organizer):
    return Event.objects.create(
        organizer=organizer, title="Listed", venue_name="V", city="Pekanbaru", capacity=5,
        start_time=at(9), end_time=at(17), status=Event.Status.PUBLISHED,
    )


def detail(event, back=None):
    url = reverse("web:event-detail", args=[event.pk])
    return f"{url}?back={quote(back, safe='')}" if back else url


def link_of(response):
    return response.context["back_url"], response.context["back_label"]


def test_plain_visit_goes_back_to_the_list(client, listed):
    assert link_of(client.get(detail(listed))) == ("/", "All events")


def test_filtered_list_is_restored(client, listed):
    response = client.get(detail(listed, "/?when=all&q=django&page=2"))
    assert link_of(response) == ("/?when=all&q=django&page=2", "Back to results")
    assert 'href="/?when=all&amp;q=django&amp;page=2"' in response.content.decode()


def test_unfiltered_list_keeps_the_plain_label(client, listed):
    assert link_of(client.get(detail(listed, "/"))) == ("/", "All events")


def test_my_registrations_and_my_events_are_remembered(client, listed):
    assert link_of(client.get(detail(listed, "/my/registrations/"))) == ("/my/registrations/", "My registrations")
    assert link_of(client.get(detail(listed, "/manage/"))) == ("/manage/", "My events")


@pytest.mark.parametrize("back", [
    "https://evil.example/", "//evil.example/", "/admin/", "/events/new/", "javascript:alert(1)", "evil", "/x?y=1",
])
def test_unknown_or_external_targets_are_ignored(client, listed, back):
    assert link_of(client.get(detail(listed, back))) == ("/", "All events")


def test_list_cards_link_with_the_current_filters(client, listed):
    html = client.get("/", {"when": "all", "q": "listed"}).content.decode()
    assert f"/events/{listed.pk}/?back=%2F%3Fwhen%3Dall%26q%3Dlisted" in html


def test_my_registrations_links_remember_the_page(attendee, listed):
    Registration.objects.create(event=listed, user=attendee)
    html = logged_in(attendee).get(reverse("web:my-registrations")).content.decode()
    assert f"/events/{listed.pk}/?back=/my/registrations/" in html


def test_register_and_cancel_keep_the_back_link(attendee, listed):
    user = logged_in(attendee)
    back = "/?q=listed"
    page = user.get(detail(listed, back)).content.decode()
    assert page.count('name="back" value="/?q=listed"') >= 1

    response = user.post(reverse("web:event-register", args=[listed.pk]), {"back": back})
    assert response.status_code == 302 and response.url == f"/events/{listed.pk}/?back=%2F%3Fq%3Dlisted"
    response = user.post(reverse("web:event-cancel", args=[listed.pk]), {"back": back})
    assert response.url == f"/events/{listed.pk}/?back=%2F%3Fq%3Dlisted"


def test_register_without_back_redirects_to_the_plain_page(attendee, listed):
    response = logged_in(attendee).post(reverse("web:event-register", args=[listed.pk]))
    assert response.url == f"/events/{listed.pk}/"
    forged = logged_in(attendee).post(reverse("web:event-cancel", args=[listed.pk]), {"back": "https://evil.example/"})
    assert forged.url == f"/events/{listed.pk}/"
