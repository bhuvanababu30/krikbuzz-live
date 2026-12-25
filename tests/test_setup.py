"""Configuration, database migrations and the admin script."""
import os
import sqlite3
import subprocess
import sys

import pytest

from app.config import BACKEND_DIR, PUBLISHED_SECRETS, Settings

GOOD_SECRET = "s" * 40


def run(*args, **env):
    return subprocess.run(
        [sys.executable, *args], cwd=BACKEND_DIR, text=True,
        capture_output=True, timeout=60,
        env={**os.environ, "JWT_SECRET_KEY": GOOD_SECRET, **env},
    )


@pytest.fixture
def new_db(tmp_path):
    path = tmp_path / "new.db"
    return path, f"sqlite:///{path.as_posix()}"


# Configuration

@pytest.mark.parametrize("secret", ["", "too-short", *PUBLISHED_SECRETS])
def test_unsafe_secret_stops_the_app(secret):
    result = run("-c", "import app.main", JWT_SECRET_KEY=secret)
    assert result.returncode != 0
    assert "JWT_SECRET_KEY" in result.stderr
    if secret:
        assert secret not in result.stderr


def test_secret_has_no_default(monkeypatch):
    monkeypatch.delenv("JWT_SECRET_KEY")
    with pytest.raises(ValueError, match="jwt_secret_key"):
        Settings(_env_file=None)


def test_cors_origins_list():
    parsed = Settings(cors_origins="https://a.example/, http://b.example")
    assert parsed.cors_origin_list == ["https://a.example", "http://b.example"]


# Migrations

def test_old_database_is_upgraded_without_losing_data(new_db):
    path, url = new_db
    assert run("-m", "alembic", "upgrade", "0001",
               DATABASE_URL=url).returncode == 0
    with sqlite3.connect(path) as db:
        # Databases from the older app have no Alembic version table.
        db.execute("DROP TABLE alembic_version")
        db.execute("INSERT INTO matches (id, team1, team2) VALUES "
                   "('played', 'A', 'B'), ('empty', 'A', 'B')")
        db.executemany(
            "INSERT INTO balls (match_id, seq, innings, over_number, "
            "ball_in_over) VALUES ('played', ?, 1, 0, ?)",
            [(1, 1), (2, 2), (3, 3)])
        before = db.execute("SELECT * FROM balls").fetchall()

    result = run("-m", "alembic", "upgrade", "head", DATABASE_URL=url)
    assert result.returncode == 0, result.stderr

    with sqlite3.connect(path) as db:
        assert db.execute("SELECT * FROM balls").fetchall() == before
        assert dict(db.execute("SELECT id, last_seq FROM matches")) == {
            "played": 3, "empty": 0}


def test_models_match_migrations(new_db):
    _, url = new_db
    assert run("-m", "alembic", "upgrade", "head",
               DATABASE_URL=url).returncode == 0
    result = run("-m", "alembic", "check", DATABASE_URL=url)
    assert result.returncode == 0, result.stdout + result.stderr


def test_app_refuses_an_unmigrated_database(new_db):
    _, url = new_db
    result = run("-c", "from app.migrations import require_current_schema as r"
                       "; r()", DATABASE_URL=url)
    assert result.returncode != 0
    assert "alembic upgrade head" in result.stderr


# Admin script

def test_admin_script(new_db):
    path, url = new_db
    run("-m", "alembic", "upgrade", "head", DATABASE_URL=url)
    env = {"DATABASE_URL": url, "ADMIN_EMAIL": "boss@example.com"}

    def admin_hash():
        with sqlite3.connect(path) as db:
            return db.execute(
                "SELECT role, hashed_password FROM users").fetchall()

    assert run("create_admin.py", **env, ADMIN_PASSWORD="").returncode == 1
    assert run("create_admin.py", **env, ADMIN_PASSWORD="short").returncode == 1
    assert admin_hash() == []

    first = run("create_admin.py", **env, ADMIN_PASSWORD="first-password-1")
    assert first.returncode == 0
    assert "first-password-1" not in first.stdout + first.stderr
    [(role, original)] = admin_hash()
    assert role == "admin"

    # Without the flag an existing password is left alone.
    run("create_admin.py", **env, ADMIN_PASSWORD="second-password-2")
    assert admin_hash() == [("admin", original)]

    run("create_admin.py", "--reset-password", **env,
        ADMIN_PASSWORD="second-password-2")
    [(_, changed)] = admin_hash()
    assert changed != original
