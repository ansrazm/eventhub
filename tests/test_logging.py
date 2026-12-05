import logging

import pytest

from apps.common.middleware import RequestLogMiddleware  # noqa: F401  (import check)

from .conftest import at

pytestmark = pytest.mark.django_db


def test_response_carries_generated_request_id(anon):
    res = anon.get("/health/")
    assert len(res["X-Request-ID"]) == 32


def test_incoming_request_id_is_propagated(anon):
    assert anon.get("/health/", HTTP_X_REQUEST_ID="trace-abc.123")["X-Request-ID"] == "trace-abc.123"


def test_unsafe_request_id_is_replaced(anon):
    res = anon.get("/health/", HTTP_X_REQUEST_ID="bad id\nwith injection")
    assert res["X-Request-ID"] != "bad id\nwith injection" and len(res["X-Request-ID"]) == 32


def test_access_log_line_written_with_level_by_status(anon, caplog):
    with caplog.at_level(logging.INFO, logger="apps.request"):
        anon.get("/health/")
        anon.get("/api/v1/events/99999/")
    ok, missing = [r for r in caplog.records if r.name == "apps.request"][:2]
    assert ok.levelno == logging.INFO and "-> 200" in ok.getMessage()
    assert missing.levelno == logging.WARNING and "-> 404" in missing.getMessage()


def test_request_id_attached_to_business_logs(att_client, event, caplog):
    with caplog.at_level(logging.INFO, logger="apps"):
        att_client.post(f"/api/v1/events/{event.pk}/register/", HTTP_X_REQUEST_ID="req-42")
    created = [r for r in caplog.records if "registration created" in r.getMessage()]
    assert created and all(getattr(r, "request_id", None) == "req-42" for r in created)


def test_schedule_conflict_is_logged_as_warning(org_client, event, track_a, caplog):
    body = {"event": event.pk, "track": track_a.pk, "title": "T",
            "start_time": at(10).isoformat(), "end_time": at(11).isoformat()}
    org_client.post("/api/v1/sessions/", body, format="json")
    with caplog.at_level(logging.WARNING, logger="apps"):
        org_client.post("/api/v1/sessions/", body, format="json")
    assert any("track conflict" in r.getMessage() and r.levelno == logging.WARNING for r in caplog.records)


def test_event_full_is_logged(event, attendee, attendee2, other_organizer, caplog):
    from .conftest import client_for

    client_for(attendee).post(f"/api/v1/events/{event.pk}/register/")
    client_for(attendee2).post(f"/api/v1/events/{event.pk}/register/")
    with caplog.at_level(logging.WARNING, logger="apps"):
        client_for(other_organizer).post(f"/api/v1/events/{event.pk}/register/")
    assert any("event full" in r.getMessage() for r in caplog.records)
