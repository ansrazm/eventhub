import re

import pytest
from django.test import Client, RequestFactory
from django.views.defaults import server_error

pytestmark = pytest.mark.django_db


def logged_in(user):
    c = Client()
    c.force_login(user)
    return c


def current_links(html):
    """Link texts that carry aria-current (the nav is rendered twice: desktop + mobile menu)."""
    return re.findall(r'aria-current="page"[^>]*>([^<]+)</a>', html)


def test_active_nav_item_is_marked_current(attendee):
    html = logged_in(attendee).get("/my/registrations/").content.decode()
    assert current_links(html) == ["My registrations"] * 2


def test_event_pages_mark_events_as_current(client, event):
    assert set(current_links(client.get("/").content.decode())) == {"Events"}
    assert set(current_links(client.get(f"/events/{event.pk}/").content.decode())) == {"Events"}


def test_login_page_marks_login_as_current(client):
    assert set(current_links(client.get("/login/").content.decode())) == {"Log in"}


def test_error_pages_render_without_a_resolved_url(client):
    # 404 has no resolver_match; the nav must not crash on it.
    assert client.get("/definitely/not/here/").status_code == 404


def test_errors_are_alerts_and_successes_are_status(attendee, event):
    c = logged_in(attendee)
    c.post(f"/events/{event.pk}/register/")
    html = c.post(f"/events/{event.pk}/register/", follow=True).content.decode()
    assert 'role="alert"' in html and 'role="status"' in html


def test_event_page_has_meta_description_and_open_graph(client, event):
    html = client.get(f"/events/{event.pk}/").content.decode()
    assert '<meta name="description" content="' in html and "Hall A, Pekanbaru" in html
    assert '<meta property="og:title" content="PyCon Test">' in html


def test_other_pages_get_the_default_meta_description(client, db):
    assert 'name="description" content="Browse technical events' in client.get("/").content.decode()


def test_meta_description_does_not_allow_html_injection(client, organizer):
    from apps.events.models import Event

    from .conftest import at

    ev = Event.objects.create(title="x", venue_name='v"><script>1</script>', capacity=1,
                              start_time=at(9), end_time=at(10), organizer=organizer, description="<b>bold</b>")
    html = client.get(f"/events/{ev.pk}/").content.decode()
    assert "<script>1</script>" not in html and "&quot;&gt;&lt;script&gt;" in html


def test_500_page_is_standalone_and_friendly():
    res = server_error(RequestFactory().get("/boom"))
    assert res.status_code == 500
    body = res.content.decode()
    assert "Something went wrong" in body and "web/css/app.css" in body
