import pytest
from django.core.cache import cache
from rest_framework.throttling import SimpleRateThrottle

from .conftest import PASSWORD

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def clean_cache():
    cache.clear()
    yield
    cache.clear()


def test_auth_endpoints_are_rate_limited(anon, attendee, monkeypatch):
    monkeypatch.setitem(SimpleRateThrottle.THROTTLE_RATES, "auth", "3/min")
    bad = {"username": "attendee", "password": "wrong"}
    codes = [anon.post("/api/v1/auth/token/", bad, format="json").status_code for _ in range(4)]
    assert codes == [401, 401, 401, 429]


def test_throttled_response_tells_client_when_to_retry(anon, attendee, monkeypatch):
    monkeypatch.setitem(SimpleRateThrottle.THROTTLE_RATES, "auth", "1/min")
    anon.post("/api/v1/auth/token/", {"username": "attendee", "password": PASSWORD}, format="json")
    res = anon.post("/api/v1/auth/token/", {"username": "attendee", "password": PASSWORD}, format="json")
    assert res.status_code == 429 and int(res["Retry-After"]) > 0


def test_register_is_rate_limited(anon, monkeypatch):
    monkeypatch.setitem(SimpleRateThrottle.THROTTLE_RATES, "auth", "2/min")
    codes = [
        anon.post("/api/v1/auth/register/",
                  {"username": f"u{i}", "email": f"u{i}@example.com", "password": PASSWORD}, format="json").status_code
        for i in range(3)
    ]
    assert codes == [201, 201, 429]


def test_anonymous_global_limit_applies_to_read_endpoints(anon, monkeypatch):
    monkeypatch.setitem(SimpleRateThrottle.THROTTLE_RATES, "anon", "2/min")
    codes = [anon.get("/api/v1/events/").status_code for _ in range(3)]
    assert codes == [200, 200, 429]


def test_authenticated_users_use_their_own_bucket(att_client, anon, monkeypatch):
    monkeypatch.setitem(SimpleRateThrottle.THROTTLE_RATES, "anon", "1/min")
    anon.get("/api/v1/events/")
    assert anon.get("/api/v1/events/").status_code == 429
    assert att_client.get("/api/v1/events/").status_code == 200  # separate per-user bucket
