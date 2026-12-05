import pytest

from .conftest import PASSWORD, client_for

pytestmark = pytest.mark.django_db

REGISTER = "/api/v1/auth/register/"


def payload(**over):
    data = {"username": "newbie", "email": "newbie@example.com", "password": PASSWORD}
    data.update(over)
    return data


def test_register_creates_attendee(anon):
    res = anon.post(REGISTER, payload(), format="json")
    assert res.status_code == 201
    assert "password" not in res.data


def test_register_ignores_role_escalation(anon):
    from django.contrib.auth import get_user_model

    anon.post(REGISTER, payload(role="organizer", is_staff=True), format="json")
    user = get_user_model().objects.get(username="newbie")
    assert user.role == "attendee" and not user.is_staff


def test_register_duplicate_email_rejected(anon, attendee):
    res = anon.post(REGISTER, payload(email=attendee.email.upper()), format="json")
    assert res.status_code == 400 and "email" in res.data


def test_register_weak_password_rejected(anon):
    res = anon.post(REGISTER, payload(password="123"), format="json")
    assert res.status_code == 400


def test_token_and_me_flow(anon, attendee):
    res = anon.post("/api/v1/auth/token/", {"username": "attendee", "password": PASSWORD}, format="json")
    assert res.status_code == 200 and {"access", "refresh"} <= set(res.data)

    authed = client_for()
    authed.credentials(HTTP_AUTHORIZATION=f"Bearer {res.data['access']}")
    me = authed.get("/api/v1/auth/me/")
    assert me.status_code == 200 and me.data["username"] == "attendee"

    refreshed = anon.post("/api/v1/auth/token/refresh/", {"refresh": res.data["refresh"]}, format="json")
    assert refreshed.status_code == 200 and "access" in refreshed.data


def test_bad_credentials_401(anon, attendee):
    res = anon.post("/api/v1/auth/token/", {"username": "attendee", "password": "nope"}, format="json")
    assert res.status_code == 401


def test_me_requires_auth(anon):
    assert anon.get("/api/v1/auth/me/").status_code == 401
