"""Shared test setup.

The tests always use a temporary database. They never open backend/krikbuzz.db.
See databases.py for running them on PostgreSQL.
"""
import os
import tempfile
import uuid
from pathlib import Path

import pytest
from sqlalchemy import make_url

from databases import new_database

TEST_DB = new_database(Path(tempfile.mkdtemp(prefix="krikbuzz-tests-")))

# These must be set before anything from `app` is imported.
os.environ["DATABASE_URL"] = TEST_DB
# Never call the real AI service, even if backend/.env has a key.
os.environ["ANTHROPIC_API_KEY"] = ""
os.environ["ENVIRONMENT"] = "development"
os.environ["SIMULATOR_ENABLED"] = "false"
os.environ["JWT_SECRET_KEY"] = uuid.uuid4().hex + uuid.uuid4().hex

from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from ai_mock import mock_client  # noqa: E402
from app import commentator as commentator_module  # noqa: E402
from app.config import BACKEND_DIR  # noqa: E402
from app.auth import create_access_token  # noqa: E402
from app.database import SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.models import User  # noqa: E402
from app.services.ai import ai  # noqa: E402

assert engine.url.database == make_url(TEST_DB).database, (
    "Refusing to run: the tests are not using the temporary database"
)


@pytest.fixture(scope="session")
def client():
    command.upgrade(Config(str(BACKEND_DIR / "alembic.ini")), "head")
    with TestClient(app) as test_client:
        yield test_client


def _signup(client, name):
    response = client.post("/api/auth/signup", json={
        "email": f"{name}-{uuid.uuid4().hex[:8]}@example.com",
        "password": "correct-horse-battery",
        "name": name,
    })
    assert response.status_code == 200, response.text
    body = response.json()
    return {"Authorization": f"Bearer {body['token']}"}, body["user"]["id"]


@pytest.fixture(scope="session")
def fan(client):
    return _signup(client, "Fan")[0]


@pytest.fixture(scope="session")
def admin(client):
    headers, user_id = _signup(client, "Admin")
    with SessionLocal() as db:
        db.get(User, user_id).role = "admin"
        db.commit()
    return headers


@pytest.fixture
def make_fans():
    """Create fans directly, because hashing many passwords is slow."""
    def make(*names):
        with SessionLocal() as db:
            users = [User(name=name, email=f"{uuid.uuid4().hex}@example.com",
                          hashed_password="unused") for name in names]
            db.add_all(users)
            db.commit()
            return [
                {"Authorization": f"Bearer {create_access_token(user.id)}"}
                for user in users
            ]
    return make


@pytest.fixture
def ai_on(client, monkeypatch):
    """Turn on AI commentary and answers. `reply` stands in for Claude."""
    monkeypatch.setattr(commentator_module, "CHECK_SECONDS", 0.02)

    def use(reply):
        requests = []
        monkeypatch.setattr(ai, "_client", mock_client(reply, requests))
        monkeypatch.setattr(ai, "_failures", 0)
        monkeypatch.setattr(ai, "_paused_until", 0.0)
        client.portal.call(commentator_module.commentator.start)
        return requests

    yield use
    client.portal.call(commentator_module.commentator.stop)


class MatchHelper:
    """A fresh match plus short helpers to score it over the real API."""

    def __init__(self, client, admin, fan):
        self.client, self.admin, self.fan = client, admin, fan
        self.id = f"T_{uuid.uuid4().hex[:10]}"
        response = client.post("/api/matches/", headers=admin, json={
            "id": self.id, "team1": "Chennai", "team2": "Mumbai",
            "status": "live",
        })
        assert response.status_code == 201, response.text

    def post_ball(self, **fields):
        body = {"innings": 1, "batter": "Bat A", "bowler": "Bowl A", **fields}
        return self.client.post(
            f"/api/matches/{self.id}/balls", json=body, headers=self.admin
        )

    def ball(self, **fields):
        response = self.post_ball(**fields)
        assert response.status_code == 201, response.text
        return response.json()

    def get(self, path, **params):
        response = self.client.get(
            f"/api/matches/{self.id}/{path}", params=params, headers=self.fan
        )
        assert response.status_code == 200, response.text
        return response.json()

    def end_innings(self):
        response = self.client.post(
            f"/api/matches/{self.id}/complete-innings", headers=self.admin
        )
        assert response.status_code == 200, response.text
        return response.json()


@pytest.fixture
def match(client, admin, fan):
    return MatchHelper(client, admin, fan)
