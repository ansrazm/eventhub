import pytest
from django.urls import reverse

from apps.events.models import Event
from apps.registrations.models import Registration

from .test_web_manage import event, logged_in, speaker, track  # noqa: F401  (reuse the fixtures/helpers)


def test_my_events_shows_summary_stats(organizer, event, attendee):  # noqa: F811
    Registration.objects.create(event=event, user=attendee)
    Event.objects.create(
        organizer=organizer, title="Later", venue_name="X", capacity=5, status=Event.Status.DRAFT,
        start_time=event.start_time, end_time=event.end_time,
    )
    page = logged_in(organizer).get(reverse("web:manage-events"))
    stats = page.context["stats"]
    assert stats["total"] == 2 and stats["drafts"] == 1
    assert stats["published"] == (1 if event.status == Event.Status.PUBLISHED else 0)
    assert b"Seats filled" in page.content and b">View<" in page.content


def test_my_events_without_events_has_no_stats_block(organizer):
    page = logged_in(organizer).get(reverse("web:manage-events"))
    assert page.context["stats"]["total"] == 0
    assert b"Seats filled" not in page.content


@pytest.mark.parametrize("name", ["event-create"])
def test_event_form_is_grouped_into_sections(organizer, name):
    page = logged_in(organizer).get(reverse(f"web:{name}"))
    titles = [s["title"] for s in page.context["sections"]]
    assert titles == ["Basics", "Venue", "Schedule", "Publishing"]
    grouped = [f.name for s in page.context["sections"] for f in s["fields"]]
    assert sorted(grouped) == sorted(page.context["form"].fields)


def test_edit_form_uses_the_same_sections(organizer, event):  # noqa: F811
    page = logged_in(organizer).get(reverse("web:event-edit", args=[event.pk]))
    assert len(page.context["sections"]) == 4 and b"Publishing" in page.content


def test_flat_forms_still_render_without_sections(organizer):
    page = logged_in(organizer).get(reverse("web:speaker-create"))
    assert page.status_code == 200 and page.context["sections"] == []


def test_nav_badge_only_for_organizers(organizer, attendee):  # noqa: F811
    url = reverse("web:event-list")
    assert b">Organizer<" in logged_in(organizer).get(url).content
    assert b">Attendee<" not in logged_in(attendee).get(url).content


def test_speaker_checkboxes_are_styled_through_the_list_wrapper(organizer, event):  # noqa: F811
    page = logged_in(organizer).get(reverse("web:session-create", args=[event.pk]))
    html = page.content.decode()
    assert "[&amp;_input]:h-4" in html


def test_event_page_links_to_maps_for_real_venues(client, event):  # noqa: F811
    event.status = Event.Status.PUBLISHED
    event.venue_name, event.venue_address, event.city = "Convention Hall", "Jl. Pattimura 1", "Pekanbaru"
    event.save()
    html = client.get(reverse("web:event-detail", args=[event.pk])).content.decode()
    assert "google.com/maps/search/?api=1&amp;query=Convention+Hall%2C+Jl.+Pattimura+1%2C+Pekanbaru" in html
    assert "Open in Maps" in html


@pytest.mark.parametrize("name", ["TBA", "Online", " virtual "])
def test_no_maps_link_without_a_real_place(client, event, name):  # noqa: F811
    event.status = Event.Status.PUBLISHED
    event.venue_name = name
    event.save()
    assert "Open in Maps" not in client.get(reverse("web:event-detail", args=[event.pk])).content.decode()


def test_event_page_embeds_a_map_for_real_venues(client, event):  # noqa: F811
    event.status = Event.Status.PUBLISHED
    event.venue_name, event.city = "Convention Hall", "Pekanbaru"
    event.save()
    html = client.get(reverse("web:event-detail", args=[event.pk])).content.decode()
    assert "<iframe" in html and "maps.google.com/maps?q=Convention+Hall%2C+Pekanbaru&amp;output=embed" in html


def test_no_map_embed_without_a_real_place(client, event):  # noqa: F811
    event.status = Event.Status.PUBLISHED
    event.venue_name = "TBA"
    event.save()
    assert "<iframe" not in client.get(reverse("web:event-detail", args=[event.pk])).content.decode()


# -- speaker management ---------------------------------------------------------------------


def test_speaker_list_offers_edit_and_delete(organizer, speaker):  # noqa: F811
    page = logged_in(organizer).get(reverse("web:speaker-list"))
    assert reverse("web:speaker-edit", args=[speaker.pk]).encode() in page.content
    assert reverse("web:speaker-delete", args=[speaker.pk]).encode() in page.content


def test_speaker_edit_updates_and_keeps_email_unique(organizer, speaker):  # noqa: F811
    from apps.events.models import Speaker

    other = Speaker.objects.create(name="Other", email="other@example.com")
    client = logged_in(organizer)
    url = reverse("web:speaker-edit", args=[speaker.pk])
    assert client.get(url).status_code == 200
    clash = client.post(url, {"name": speaker.name, "email": other.email})
    assert clash.status_code == 200 and Speaker.objects.get(pk=speaker.pk).email != other.email
    ok = client.post(url, {"name": "Renamed", "email": speaker.email, "company": "ACME", "bio": ""})
    assert ok.status_code == 302 and Speaker.objects.get(pk=speaker.pk).name == "Renamed"


def test_speaker_delete_is_post_only_and_drops_them_from_sessions(organizer, event, track, speaker):  # noqa: F811
    from apps.events.models import Session, Speaker

    session = Session.objects.create(
        event=event, track=track, title="Talk", start_time=event.start_time, end_time=event.end_time
    )
    session.speakers.add(speaker)
    client = logged_in(organizer)
    url = reverse("web:speaker-delete", args=[speaker.pk])
    assert client.get(url).status_code == 405 and Speaker.objects.filter(pk=speaker.pk).exists()
    assert client.post(url).status_code == 302
    assert not Speaker.objects.filter(pk=speaker.pk).exists() and session.speakers.count() == 0


def test_speaker_management_requires_an_organizer(attendee, speaker):  # noqa: F811
    client = logged_in(attendee)
    assert client.get(reverse("web:speaker-edit", args=[speaker.pk])).status_code == 403
    assert client.post(reverse("web:speaker-delete", args=[speaker.pk])).status_code == 403
