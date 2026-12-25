"""Configuration, database migrations and the admin script."""
import os
import subprocess
import sys

import pytest

from app.config import BACKEND_DIR, PUBLISHED_SECRETS, Settings
from databases import new_database, open_database

GOOD_SECRET = "s" * 40


def run(*args, **env):
    return subprocess.run(
        [sys.executable, *args], cwd=BACKEND_DIR, text=True,
        capture_output=True, timeout=60,
        env={**os.environ, "JWT_SECRET_KEY": GOOD_SECRET, **env},
    )


@pytest.fixture
def new_db(tmp_path):
    return new_database(tmp_path)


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
    url = new_db
    assert run("-m", "alembic", "upgrade", "0001",
               DATABASE_URL=url).returncode == 0
    with open_database(url) as execute:
        # Databases from the older app have no Alembic version table.
        execute("DROP TABLE alembic_version")
        execute("INSERT INTO matches (id, team1, team2) VALUES "
                   "('played', 'A', 'B'), ('empty', 'A', 'B')")
        execute(
            "INSERT INTO balls (match_id, seq, innings, over_number, "
            "ball_in_over) VALUES ('played', :n, 1, 0, :n)",
            {"n": 1}, {"n": 2}, {"n": 3})
        columns = ", ".join(execute("SELECT * FROM balls").keys())
        before = execute(f"SELECT {columns} FROM balls").fetchall()

    result = run("-m", "alembic", "upgrade", "head", DATABASE_URL=url)
    assert result.returncode == 0, result.stderr

    with open_database(url) as execute:
        assert execute(
            f"SELECT {columns} FROM balls").fetchall() == before
        assert dict(
            execute("SELECT id, last_seq FROM matches").all()) == {
            "played": 3, "empty": 0}


def test_models_match_migrations(new_db):
    url = new_db
    assert run("-m", "alembic", "upgrade", "head",
               DATABASE_URL=url).returncode == 0
    result = run("-m", "alembic", "check", DATABASE_URL=url)
    assert result.returncode == 0, result.stdout + result.stderr


def test_app_refuses_an_unmigrated_database(new_db):
    url = new_db
    result = run("-c", "from app.migrations import require_current_schema as r"
                       "; r()", DATABASE_URL=url)
    assert result.returncode != 0
    assert "alembic upgrade head" in result.stderr


# Admin script

def test_admin_script(new_db):
    url = new_db
    run("-m", "alembic", "upgrade", "head", DATABASE_URL=url)
    env = {"DATABASE_URL": url, "ADMIN_EMAIL": "boss@example.com"}

    def admin_hash():
        with open_database(url) as execute:
            return execute(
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


# Migration 0003

def test_cycle_migration_keeps_rows_and_can_be_undone(new_db):
    url = new_db

    def migrate(*args):
        return run("-m", "alembic", *args, DATABASE_URL=url)

    def rows(execute):
        return {
            table: execute(f"SELECT {columns} FROM {table}").fetchall()
            for table, columns in {
                "matches": "id, team1, team2, last_seq",
                "balls": "id, match_id, seq, innings, total_runs",
                "predictions": "id, match_id, user_id, innings, over, "
                               "bucket, points, scored",
            }.items()
        }

    assert migrate("upgrade", "0002").returncode == 0
    with open_database(url) as execute:
        execute("INSERT INTO users (id, name, email, hashed_password, role)"
                   " VALUES (1, 'U', 'u@example.com', 'x', 'fan')")
        execute("INSERT INTO matches (id, team1, team2, last_seq)"
                   " VALUES ('demo', 'A', 'B', 1)")
        execute("INSERT INTO balls (match_id, seq, innings, over_number,"
                   " ball_in_over, total_runs) VALUES ('demo', 1, 1, 0, 1, 4)")
        execute("INSERT INTO predictions (match_id, user_id, innings, over,"
                   " bucket, points, scored) VALUES ('demo',1,1,1,'6-10',10,TRUE)")
        before = rows(execute)
    assert len(before["predictions"]) == 1

    result = migrate("upgrade", "0003")
    assert result.returncode == 0, result.stderr
    with open_database(url) as execute:
        assert rows(execute) == before
        assert execute(
            "SELECT overs_limit, cycle FROM matches").fetchall() == [(20, 1)]
        for table in ("balls", "predictions"):
            assert execute(
                f"SELECT cycle FROM {table}").fetchall() == [(1,)]

    result = migrate("downgrade", "0002")
    assert result.returncode == 0, result.stderr
    with open_database(url) as execute:
        assert rows(execute) == before

    # Once a match has been replayed, undoing it would mix the scores.
    assert migrate("upgrade", "0003").returncode == 0
    with open_database(url) as execute:
        execute("UPDATE matches SET cycle = 2")
    assert migrate("downgrade", "0002").returncode != 0


# Migration 0006

def test_chat_migration_numbers_old_messages(new_db):
    url = new_db

    def migrate(*args):
        return run("-m", "alembic", *args, DATABASE_URL=url)

    assert migrate("upgrade", "0005").returncode == 0
    with open_database(url) as execute:
        execute("INSERT INTO users (id, name, email, hashed_password, role)"
                   " VALUES (1, 'U', 'u@example.com', 'x', 'fan')")
        execute("INSERT INTO matches (id, team1, team2) VALUES "
                   "('a', 'A', 'B'), ('b', 'A', 'B')")
        execute(
            "INSERT INTO chat_messages (match_id, user_id, text)"
            " VALUES (:match, 1, :text)", {"match": "a", "text": "1"},
            {"match": "b", "text": "2"}, {"match": "a", "text": "3"})

    result = migrate("upgrade", "head")
    assert result.returncode == 0, result.stderr
    with open_database(url) as execute:
        assert execute(
            "SELECT match_id, seq, text FROM chat_messages ORDER BY id"
        ).fetchall() == [("a", 1, "1"), ("b", 1, "2"), ("a", 2, "3")]
        assert dict(execute(
            "SELECT match_id, last_seq FROM chat_counters").all()) == {"a": 2, "b": 1}


# Migration 0007

def test_commentary_migration_keeps_rows_and_can_be_undone(new_db):
    url = new_db

    def migrate(*args):
        result = run("-m", "alembic", *args, DATABASE_URL=url)
        assert result.returncode == 0, result.stderr

    def rows(columns="id, match_id, seq, commentary"):
        with open_database(url) as execute:
            return execute(
                f"SELECT {columns} FROM balls ORDER BY id").fetchall()

    migrate("upgrade", "0006")
    with open_database(url) as execute:
        execute("INSERT INTO matches (id, team1, team2, last_seq) "
                   "VALUES ('a', 'A', 'B', 2)")
        execute(
            "INSERT INTO balls (match_id, seq, innings, over_number, "
            "ball_in_over, commentary) VALUES ('a', :n, 1, 0, :n, :text)",
            {"n": 1, "text": "Mine"}, {"n": 2, "text": None})
    before = rows()

    migrate("upgrade", "head")
    assert rows() == before
    assert rows("commentary_source, commentary_seq") == [
        ("scorer", None), (None, None)]
    migrate("downgrade", "0006")
    assert rows() == before
