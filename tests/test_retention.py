"""Cleaning up old demo games, with temporary data only."""
import os
import random
import subprocess
import sys
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest

from app import simulator
from app.config import BACKEND_DIR, settings
from app.database import SessionLocal
from app.models import (
    Ball, ChatMessage, CommentaryJob, Match, Prediction, User
)
from app.services.retention import delete_old_demo_games, old_demo_games

GAMES = 6  # the demo is then playing game 7


@pytest.fixture
def demo(client, admin, monkeypatch):
    """The demo after six finished one-over games, each with a prediction."""
    def remove():
        client.delete("/api/matches/demo?force=true", headers=admin)

    remove()
    monkeypatch.setattr(settings, "demo_overs", 1)
    simulator.ensure_demo()
    assert simulator.claim_matches("me") == ["demo"]
    rng = random.Random(3)
    with SessionLocal() as db:
        fan = User(name="Predictor", email=f"{uuid.uuid4().hex}@example.com",
                   hashed_password="unused")
        db.add(fan)
        db.commit()
        while True:
            simulator.play_one_ball("demo", "me", rng)
            match = db.get(Match, "demo", populate_existing=True)
            if match.cycle > GAMES:
                break
        db.add_all(Prediction(
            match_id="demo", user_id=fan.id, cycle=cycle, innings=1, over=1,
            bucket="0-5", points=10, scored=True)
            for cycle in range(1, GAMES + 1))
        db.commit()
    yield
    remove()


def cycles():
    with SessionLocal() as db:
        return sorted(row[0] for row in db.query(Ball.cycle).filter(
            Ball.match_id == "demo").distinct())


def everything_else():
    """All rows except the demo's balls."""
    with SessionLocal() as db:
        return [
            [tuple(row) for row in db.query(*model.__table__.columns).filter(
                *([Ball.match_id != "demo"] if model is Ball else [])
            ).order_by(*model.__table__.primary_key)]
            for model in (User, Match, Prediction, ChatMessage, Ball)
        ]


def test_only_balls_of_old_demo_games_are_deleted(demo, match, client):
    match.ball(runs_batter=4)
    for path in (match.id, "demo"):
        assert client.post(f"/api/matches/{path}/chat", headers=match.fan,
                           json={"text": "Good game"}).status_code == 201
    before = everything_else()

    removed = delete_old_demo_games(keep=2)
    assert sorted(removed) == [1, 2, 3, 4]
    assert cycles() == [5, 6, 7]  # two finished games and the one being played
    assert everything_else() == before
    assert delete_old_demo_games(keep=2) == {}  # doing it again is harmless


def test_points_stay_but_an_erased_score_is_never_shown(demo, client, fan):
    delete_old_demo_games(keep=2)

    def get(path):
        return client.get(f"/api/matches/demo/{path}", headers=fan)

    assert get("leaderboard?cycle=1").json()["leaderboard"][0]["points"] == 10
    for path in ("summary", "score", "commentary"):
        assert get(f"{path}?cycle=1").status_code == 404
        assert get(f"{path}?cycle=6").status_code == 200

    def ask(question, **extra):
        return client.post("/api/matches/demo/ask", headers=fan,
                           json={"question": question, **extra})
    assert ask("What was the score in cycle 1?").json()["answer"] == (
        "There is no cycle 1 of this match stored any more.")
    assert ask("What is the score?", cycle=1).status_code == 404
    assert "/" in ask("What was the score in cycle 6?").json()["answer"]


@pytest.mark.parametrize("change", [
    {"commentary_source": "scorer"}, {"commentary_source": None},
    {"batter": "A Real Person"}, {"bowler": "A Real Person"},
    {"batter": None},
])
def test_a_game_a_person_may_have_scored_is_kept(demo, change):
    with SessionLocal() as db:
        ball = db.query(Ball).filter(
            Ball.match_id == "demo", Ball.cycle == 3).first()
        for name, value in change.items():
            setattr(ball, name, value)
        db.commit()
    delete_old_demo_games(keep=1)
    assert cycles() == [3, 6, 7]


@pytest.mark.parametrize("keep, left", [
    (0, [1, 2, 3, 4, 5, 6, 7]),  # 0 turns it off
    (-1, [1, 2, 3, 4, 5, 6, 7]),
    (1, [6, 7]),
    (GAMES, [1, 2, 3, 4, 5, 6, 7]),
])
def test_how_many_games_are_kept(demo, keep, left):
    delete_old_demo_games(keep)
    assert cycles() == left


def test_waiting_commentary_does_not_block_it(demo):
    with SessionLocal() as db:
        ball = db.query(Ball).filter(
            Ball.match_id == "demo", Ball.cycle == 1).first()
        db.add(CommentaryJob(ball_id=ball.id, match_id="demo", created_ms=1))
        db.commit()
    delete_old_demo_games(keep=5)
    assert cycles()[0] == 2


def test_no_demo_match_is_fine(client, admin):
    client.delete("/api/matches/demo?force=true", headers=admin)
    assert delete_old_demo_games(keep=1) == {}


def test_two_servers_cleaning_while_balls_are_bowled(demo):
    stop = threading.Event()

    def bowl():
        rng = random.Random(9)
        while not stop.is_set():
            simulator.play_one_ball("demo", "me", rng)

    with ThreadPoolExecutor() as pool:
        bowling = pool.submit(bowl)
        cleaning = [pool.submit(delete_old_demo_games, 1) for _ in range(4)]
        try:
            for job in cleaning:
                job.result(timeout=30)
        finally:
            stop.set()
        bowling.result(timeout=30)

    with SessionLocal() as db:
        seqs = [row.seq for row in db.query(Ball.seq).filter(
            Ball.match_id == "demo").order_by(Ball.seq)]
        assert seqs == list(range(seqs[0], db.get(Match, "demo").last_seq + 1))
    assert 1 not in cycles()


def test_a_fan_who_was_away_for_hours_catches_up(demo, client):
    delete_old_demo_games(keep=1)
    with SessionLocal() as db:
        stored = db.query(Ball).filter(
            Ball.match_id == "demo").order_by(Ball.seq).all()
    with client.websocket_connect("/ws?matchId=demo&since=3") as ws:
        balls = [ws.receive_json() for _ in stored]
    assert [ball["seq"] for ball in balls] == [ball.seq for ball in stored]
    # Whole games are deleted, so the browser sees a new game start.
    assert (balls[0]["cycle"], balls[0]["innings"], balls[0]["over_number"],
            balls[0]["ball_in_over"]) == (6, 1, 0, 1)


def test_the_server_cleans_up_by_itself(demo, client, monkeypatch):
    monkeypatch.setattr(simulator, "CLEANUP_SECONDS", 0.05)
    monkeypatch.setattr(settings, "demo_keep_games", 1)
    cleaned = threading.Event()

    def clean(keep):
        delete_old_demo_games(keep)
        cleaned.set()

    monkeypatch.setattr(simulator, "delete_old_demo_games", clean)
    runner = simulator.Simulator()

    async def start():
        runner.start()
    client.portal.call(start)
    try:
        assert cleaned.wait(10)
    finally:
        client.portal.call(runner.stop)
    assert not {1, 2, 3, 4, 5} & set(cycles())


def test_the_command_only_shows_unless_told_to_delete(demo):
    from conftest import TEST_DB


    def run(*args):
        result = subprocess.run(
            [sys.executable, "clean_demo.py", *args], cwd=BACKEND_DIR,
            env={**os.environ, "DATABASE_URL": TEST_DB}, text=True,
            capture_output=True, timeout=60)
        assert result.returncode == 0, result.stderr
        return result.stdout

    with SessionLocal() as db:
        count = sum(old_demo_games(db, 4).values())
    assert run("--keep", "4") == f"Would delete {count} balls of 2 old demo games.\n"
    assert cycles()[0] == 1
    assert run("--keep", "4", "--delete").startswith(f"Deleted {count} balls")
    assert cycles()[0] == 3
