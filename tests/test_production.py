"""Settings for a public server, and values PostgreSQL cannot store."""
import pytest
from starlette.websockets import WebSocketDisconnect

from app.config import Settings, load_settings

GOOD = {
    "environment": "production",
    "database_url": "postgresql://user:password@db.example/krikbuzz",
    "cors_origins": "https://krikbuzz.example",
}


def test_good_production_settings():
    settings = Settings(_env_file=None, **GOOD)
    assert settings.sqlalchemy_url == (
        "postgresql+psycopg://user:password@db.example/krikbuzz")


@pytest.mark.parametrize("change, problem", [
    ({"database_url": "sqlite:///krikbuzz.db"}, "PostgreSQL"),
    ({"cors_origins": ""}, "CORS_ORIGINS"),
    ({"cors_origins": "*"}, "CORS_ORIGINS"),
    ({"cors_origins": "https://*"}, "CORS_ORIGINS"),
    ({"cors_origins": "http://krikbuzz.example"}, "CORS_ORIGINS"),
    ({"cors_origins": "https://krikbuzz.example,http://localhost:5173"},
     "CORS_ORIGINS"),
    ({"environment": "prodution"}, "environment"),
])
def test_unsafe_production_settings_are_refused(change, problem):
    with pytest.raises(ValueError, match=problem):
        Settings(_env_file=None, **{**GOOD, **change})


def test_the_reason_is_shown_without_the_values(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("CORS_ORIGINS", "http://secret-place.example")
    with pytest.raises(SystemExit) as stopped:
        load_settings()
    message = str(stopped.value)
    assert "https://" in message
    assert "secret-place" not in message


@pytest.mark.parametrize("given", ["postgres", "postgresql"])
def test_hosting_companies_write_the_address_in_two_ways(given):
    settings = Settings(_env_file=None, database_url=f"{given}://u:p%40@h/d")
    assert settings.sqlalchemy_url == "postgresql+psycopg://u:p%40@h/d"


def test_a_nul_character_is_a_bad_request_not_a_crash(client, admin, match):
    def signup(**changes):
        return client.post("/api/auth/signup", json={
            "name": "Fan", "email": "nul@example.com",
            "password": "correct-horse-battery", **changes})

    def post(path, **body):
        return client.post(f"/api/matches{path}", json=body, headers=admin)

    answers = [
        signup(name="Fa\0n"), signup(email="n\0l@example.com"),
        client.post("/api/auth/login",
                    json={"email": "a\0", "password": "whatever"}),
        client.get("/api/matches/a%00b", headers=admin),
        client.get("/api/matches/a%00b/balls", headers=admin),
        post("/a%00b/ask", question="What is the score?"),
        post(f"/{match.id}/ask", question="Is \0 out?"),
        post("", id="NUL", team1="Che\0nai", team2="Mumbai"),
        post(f"/{match.id}/balls", innings=1, batter="A\0", bowler="B"),
        client.get(f"/api/matches/{match.id}/balls",
                   params={"since": 10 ** 18}, headers=admin),
        client.get(f"/api/matches/{match.id}/balls",
                   params={"since": 10 ** 30}, headers=admin),
    ]
    assert [r.status_code for r in answers if r.status_code >= 500] == []
    client.delete("/api/matches/NUL?force=true", headers=admin)

    with client.websocket_connect("/ws?matchId=a%00b") as ws:
        with pytest.raises(WebSocketDisconnect) as closed:
            ws.receive_json()
    assert closed.value.code == 4400
