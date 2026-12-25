import uuid
from datetime import datetime, timedelta, timezone

import pytest
from jose import jwt

from app.auth import SECRET_KEY

OLD_PUBLIC_SECRET = "dev-only-change-this-secret-before-deployment"


def signup(client, **changes):
    body = {
        "email": f"{uuid.uuid4().hex[:8]}@example.com",
        "password": "password", "name": "User", **changes,
    }
    return client.post("/api/auth/signup", json=body)


def me(client, token):
    return client.get(
        "/api/auth/me", headers={"Authorization": f"Bearer {token}"}
    )


def test_health(client):
    assert client.get("/api/health").json() == {"status": "ok"}


def test_signup_then_login(client):
    created = signup(client, email="  New.User@Example.com ")
    assert created.status_code == 200
    assert set(created.json()) == {"token", "user"}
    assert created.json()["user"]["email"] == "new.user@example.com"
    assert created.json()["user"]["role"] == "fan"

    login = client.post("/api/auth/login", json={
        "email": "NEW.user@example.com", "password": "password",
    })
    assert login.status_code == 200
    assert me(client, login.json()["token"]).status_code == 200


def test_duplicate_email_and_wrong_password(client):
    email = signup(client).json()["user"]["email"]
    assert signup(client, email=email.upper()).status_code == 409
    for password in ("wrong", "nul\x00byte"):
        response = client.post(
            "/api/auth/login", json={"email": email, "password": password}
        )
        assert response.status_code == 401


def test_signup_cannot_choose_a_role(client):
    assert signup(client, role="admin").json()["user"]["role"] == "fan"


@pytest.mark.parametrize("changes", [
    {"email": "notanemail"}, {"email": "a@b"}, {"email": "a b@example.com"},
    {"password": "short"}, {"password": "p" * 73}, {"password": "é" * 40},
    {"password": "nul\x00inside"}, {"name": "   "},
])
def test_invalid_signup(client, changes):
    assert signup(client, **changes).status_code == 422


def test_forged_and_expired_tokens_are_rejected(client):
    user_id = str(signup(client).json()["user"]["id"])
    now = datetime.now(timezone.utc)
    future, past = now + timedelta(hours=1), now - timedelta(hours=1)

    def token(expires, secret):
        return jwt.encode({"sub": user_id, "exp": expires}, secret, "HS256")

    assert me(client, token(future, SECRET_KEY)).status_code == 200
    assert me(client, token(future, OLD_PUBLIC_SECRET)).status_code == 401
    assert me(client, token(past, SECRET_KEY)).status_code == 401
    assert me(client, "nonsense").status_code == 401


ADMIN_ONLY = [
    ("POST", "/api/matches", {"id": "nope", "team1": "AA", "team2": "BB"}),
    ("PUT", "/api/matches/{id}", {"team1": "Changed"}),
    ("DELETE", "/api/matches/{id}?force=true", None),
    ("POST", "/api/matches/{id}/complete-innings", None),
    ("POST", "/api/matches/{id}/balls",
     {"innings": 1, "batter": "A", "bowler": "B"}),
    ("POST", "/api/matches/{id}/simulate", {}),
    ("GET", "/api/matches/{id}/simulate", None),
    ("DELETE", "/api/matches/{id}/simulate", None),
    ("PUT", "/api/matches/{id}/lineups", {}),
]


@pytest.mark.parametrize("method, path, body", ADMIN_ONLY)
def test_admin_endpoints(client, fan, match, method, path, body):
    url = path.format(id=match.id)
    assert client.request(method, url, json=body).status_code == 401
    assert client.request(
        method, url, json=body, headers=fan
    ).status_code == 403


@pytest.mark.parametrize("path", [
    "", "/{id}", "/{id}/summary", "/{id}/lineups", "/{id}/leaderboard",
    "/{id}/predictions",
    "/{id}/chat", "/{id}/balls", "/{id}/score", "/{id}/commentary",
    "/{id}/batting-stats?batter=A", "/{id}/bowling-stats?bowler=B",
])
def test_reading_needs_a_login(client, match, path):
    url = "/api/matches" + path.format(id=match.id)
    assert client.get(url).status_code == 401
