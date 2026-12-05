from datetime import timedelta

import pytest
from django.utils import timezone

from apps.events.models import Event
from apps.registrations.models import Registration

from .conftest import client_for

pytestmark = pytest.mark.django_db


def reg_url(event):
    return f"/api/v1/events/{event.pk}/register/"


def test_register_success(att_client, event):
    res = att_client.post(reg_url(event))
    assert res.status_code == 201 and res.data["status"] == "confirmed"
    assert att_client.get(f"/api/v1/events/{event.pk}/").data["available_seats"] == 1


def test_register_requires_authentication(anon, event):
    assert anon.post(reg_url(event)).status_code == 401


def test_duplicate_registration_is_409(att_client, event):
    att_client.post(reg_url(event))
    res = att_client.post(reg_url(event))
    assert res.status_code == 409 and res.data["detail"].code == "already_registered"
    assert Registration.objects.filter(event=event).count() == 1


def test_capacity_is_enforced(event, attendee, attendee2, other_organizer):
    assert client_for(attendee).post(reg_url(event)).status_code == 201
    assert client_for(attendee2).post(reg_url(event)).status_code == 201
    res = client_for(other_organizer).post(reg_url(event))
    assert res.status_code == 409 and res.data["detail"].code == "event_full"


def test_already_registered_beats_full_message(event, attendee, attendee2):
    event.capacity = 1
    event.save()
    client_for(attendee).post(reg_url(event))
    assert client_for(attendee).post(reg_url(event)).data["detail"].code == "already_registered"
    assert client_for(attendee2).post(reg_url(event)).data["detail"].code == "event_full"


def test_cancel_frees_seat_and_reuses_row(event, attendee, attendee2):
    event.capacity = 1
    event.save()
    a, b = client_for(attendee), client_for(attendee2)
    a.post(reg_url(event))
    assert b.post(reg_url(event)).status_code == 409
    assert a.delete(reg_url(event)).status_code == 204
    assert b.post(reg_url(event)).status_code == 201
    assert a.post(reg_url(event)).status_code == 409  # full again
    assert Registration.objects.filter(event=event, user=attendee).count() == 1


def test_reregister_after_cancel_reuses_same_row(att_client, event, attendee):
    att_client.post(reg_url(event))
    att_client.delete(reg_url(event))
    res = att_client.post(reg_url(event))
    assert res.status_code == 201
    reg = Registration.objects.get(event=event, user=attendee)
    assert reg.status == "confirmed" and reg.cancelled_at is None


def test_cancel_without_registration_is_404(att_client, event):
    assert att_client.delete(reg_url(event)).status_code == 404


def test_cannot_register_for_draft_event_as_outsider(att_client, event):
    event.status = "draft"
    event.save()
    assert att_client.post(reg_url(event)).status_code == 404


def test_cannot_register_for_cancelled_event(org_client, event):
    event.status = "cancelled"
    event.save()
    res = org_client.post(reg_url(event))  # owner can see it, but it's closed
    assert res.status_code == 409 and res.data["detail"].code == "registration_closed"


def test_cannot_register_after_event_ended(att_client, event):
    Event.objects.filter(pk=event.pk).update(
        start_time=timezone.now() - timedelta(days=2), end_time=timezone.now() - timedelta(days=1)
    )
    assert att_client.post(reg_url(event)).data["detail"].code == "registration_closed"


def test_my_registrations_only_lists_own(att_client, event, attendee, attendee2):
    Registration.objects.create(event=event, user=attendee)
    Registration.objects.create(event=event, user=attendee2)
    res = att_client.get("/api/v1/me/registrations/")
    assert res.data["count"] == 1 and res.data["results"][0]["event"]["title"] == "PyCon Test"
    assert att_client.get("/api/v1/me/registrations/", {"status": "cancelled"}).data["count"] == 0


def test_attendee_list_is_organizer_only(event, attendee, org_client, att_client, other_organizer):
    Registration.objects.create(event=event, user=attendee)
    url = f"/api/v1/events/{event.pk}/attendees/"
    res = org_client.get(url)
    assert res.status_code == 200 and res.data["results"][0]["username"] == "attendee"
    assert att_client.get(url).status_code == 403
    assert client_for(other_organizer).get(url).status_code == 403
    assert org_client.get(url, {"search": "nobody"}).data["count"] == 0
