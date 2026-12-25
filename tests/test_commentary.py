"""AI ball commentary: written in the background, checked, and stored once."""
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import pytest

from ai_mock import FAILURES, error, said
from app import commentator as worker
from app.config import settings
from app.database import SessionLocal
from app.models import Ball, CommentaryJob, Match
from app.services.commentary import ball_facts, basic_line, find_problem
from app.websocket_manager import hub

GOOD = "Bat A finds the boundary off Bowl A!"


def facts_of(request):
    return json.loads(request["messages"][0]["content"])


def echo(request):
    """A truthful line that is different for every ball."""
    return said(f"The score moves to {facts_of(request)['score']}.")


def watch(match, query="since=0"):
    return match.client.websocket_connect(f"/ws?matchId={match.id}&{query}")


def jobs(match):
    with SessionLocal() as db:
        return db.query(CommentaryJob).filter(
            CommentaryJob.match_id == match.id).count()


def wait_until(check, seconds=10):
    end = time.monotonic() + seconds
    while not check():
        assert time.monotonic() < end, "waited too long"
        time.sleep(0.02)


def saved(match):
    return [(b["commentary"], b["commentary_source"])
            for b in match.get("balls")["balls"]]


# Generating and storing

def test_line_is_stored_and_delivered_after_the_ball(match, ai_on):
    requests = ai_on(lambda _: said(GOOD))
    with watch(match) as ws:
        match.ball(runs_batter=4)
        ball, line = ws.receive_json(), ws.receive_json()
    assert (ball["type"], ball["commentary"], ball["commentary_source"]) == (
        "ball", "Bat A hits Bowl A for 4.", "basic")
    assert line == {"type": "commentary", "commentary_seq": 1,
                    "match_id": match.id, "ball_seq": 1, "text": GOOD}
    assert saved(match) == [(GOOD, "ai")]
    [item] = match.get("commentary")
    assert (item["commentary"], item["commentary_source"]) == (GOOD, "ai")

    [request] = requests
    assert request["model"] == settings.ai_model
    assert facts_of(request) == {
        "what_happened": "Bat A hits Bowl A for 4.", "batter": "Bat A",
        "bowler": "Bowl A", "runs_from_this_ball": 4,
        "batting_team": "Chennai", "score": "4/0 after 0.1 overs",
        "batter_so_far": "4 runs off 1 ball"}


def test_without_a_key_every_ball_has_a_basic_line(match):
    match.ball()
    match.ball(is_wicket=True, dismissal="Caught")
    match.ball(extra_type="leg_bye", extras=2)
    assert saved(match) == [
        ("Dot ball from Bowl A to Bat A.", "basic"),
        ("Bat A is out, caught.", "basic"),
        ("2 leg-byes added to the score.", "basic")]
    assert jobs(match) == 0


def test_the_scorers_own_words_are_kept(match, ai_on):
    requests = ai_on(lambda _: said(GOOD))
    match.ball(commentary="What a start!")
    time.sleep(0.2)
    assert saved(match) == [("What a start!", "scorer")]
    assert requests == []


def test_missed_lines_are_replayed(match, ai_on):
    ai_on(echo)
    for _ in range(3):
        match.ball(runs_batter=1)
    wait_until(lambda: jobs(match) == 0)
    with watch(match, "since=3&commentarySince=1") as ws:
        lines = [ws.receive_json() for _ in range(2)]
    assert [line["commentary_seq"] for line in lines] == [2, 3]
    assert {line["type"] for line in lines} == {"commentary"}


# Never twice for one ball

def test_many_workers_write_each_ball_once(match, ai_on, client):
    requests = ai_on(echo)
    others = [worker.Commentator() for _ in range(3)]
    for other in others:
        client.portal.call(other.start)
    try:
        for _ in range(20):
            match.ball(runs_batter=1)
        wait_until(lambda: jobs(match) == 0)
        time.sleep(0.2)
    finally:
        for other in others:
            client.portal.call(other.stop)
    scores = [facts_of(request)["score"] for request in requests]
    assert len(scores) == len(set(scores)) == 20
    assert {source for _, source in saved(match)} == {"ai"}
    with SessionLocal() as db:
        numbers = [row[0] for row in db.query(Ball.commentary_seq).filter(
            Ball.match_id == match.id)]
        assert sorted(numbers) == list(range(1, 21))


@pytest.fixture
def queued(match, monkeypatch):
    """A ball with a job that no worker is running to pick up."""
    monkeypatch.setattr(worker.ai, "_client", object())
    ball_id = match.ball(runs_batter=4)["id"]
    return SimpleNamespace(match=match, ball_id=ball_id)


def claim(ball_id):
    return [job for job in worker.claim_jobs(1000, True) if job[0] == ball_id]


def test_a_job_can_only_be_claimed_once(queued):
    with ThreadPoolExecutor(8) as pool:
        claims = list(pool.map(lambda _: claim(queued.ball_id), range(8)))
    assert sum(len(found) for found in claims) == 1


def test_another_worker_takes_over_after_a_crash(queued, monkeypatch):
    [(_, lost)] = claim(queued.ball_id)
    later = worker.now_ms() + 20_000
    monkeypatch.setattr(worker, "now_ms", lambda: later)
    [(_, new)] = claim(queued.ball_id)

    ball, _ = worker.read_facts(queued.ball_id)
    assert worker.finish_job(ball, lost, "Too late") is False
    assert worker.finish_job(ball, new, GOOD) is True
    assert worker.finish_job(ball, new, "Again") is False
    assert saved(queued.match) == [(GOOD, "ai")]


def test_old_jobs_are_dropped(queued, monkeypatch):
    later = worker.now_ms() + worker.JOB_LIFE_MS + 1
    monkeypatch.setattr(worker, "now_ms", lambda: later)
    assert claim(queued.ball_id) == []
    assert jobs(queued.match) == 0
    assert saved(queued.match)[0][1] == "basic"


def test_unwatched_demo_costs_nothing(queued, monkeypatch):
    monkeypatch.setattr(worker, "DEMO_MATCH_ID", queued.match.id)
    # Another process may have fans watching, so the job waits a little.
    assert worker.claim_jobs(1000, False) == []
    assert jobs(queued.match) == 1
    later = worker.now_ms() + worker.UNWATCHED_WAIT_MS + 1
    monkeypatch.setattr(worker, "now_ms", lambda: later)
    assert worker.claim_jobs(1000, False) == []
    assert jobs(queued.match) == 0


def test_reading_or_watching_a_match_counts_as_interest(match):
    assert not hub.is_watched(match.id)
    with watch(match):
        wait_until(lambda: hub.is_watched(match.id))
    wait_until(lambda: not hub.is_watched(match.id))
    match.get("commentary")
    assert hub.is_watched(match.id)


def test_match_deleted_while_the_ai_is_writing(match, ai_on, admin, caplog):
    asked, release = threading.Event(), threading.Event()

    async def slow(_):
        asked.set()
        while not release.is_set():
            await worker.asyncio.sleep(0.02)
        return said(GOOD)

    ai_on(slow)
    match.ball(runs_batter=4)
    assert asked.wait(10)
    match.client.delete(f"/api/matches/{match.id}?force=true",
                        headers=admin).raise_for_status()
    release.set()
    wait_until(lambda: not worker.commentator._writing)
    assert jobs(match) == 0
    assert "Could not write commentary" not in caplog.text


# Never in the way of scoring

def test_a_slow_ai_does_not_delay_balls(match, ai_on):
    release = threading.Event()

    async def slow(request):
        while not release.is_set():
            await worker.asyncio.sleep(0.02)
        return echo(request)

    requests = ai_on(slow)
    try:
        with watch(match) as ws:
            for number in range(1, 13):
                started = time.monotonic()
                match.ball(runs_batter=1)
                message = ws.receive_json()
                assert (message["type"], message["seq"]) == ("ball", number)
                assert time.monotonic() - started < 1
            wait_until(lambda: requests)
            assert {source for _, source in saved(match)} == {"basic"}
            release.set()
            lines = [ws.receive_json() for _ in range(12)]
        assert sorted(line["ball_seq"] for line in lines) == list(range(1, 13))
    finally:
        release.set()


# When the AI fails

@pytest.mark.parametrize("reply, reason", FAILURES)
def test_failure_keeps_the_basic_line(
    match, ai_on, caplog, monkeypatch, reply, reason
):
    monkeypatch.setattr(settings, "ai_commentary_timeout_seconds", 0.3)
    requests = ai_on(reply)
    match.ball(runs_batter=4)
    wait_until(lambda: jobs(match) == 0)
    assert saved(match) == [("Bat A hits Bowl A for 4.", "basic")]
    assert len(requests) == 1
    [record] = [r for r in caplog.records if "commentary for" in r.message]
    assert any(part in record.message for part in reason.split("|"))
    assert "test-key-value" not in caplog.text


def test_rate_limit_pauses_for_as_long_as_asked(
    match, ai_on, caplog, monkeypatch
):
    replies = [error(429, **{"retry-after": "45"})]
    requests = ai_on(lambda r: replies.pop() if replies else echo(r))
    match.ball()
    wait_until(lambda: "paused for 45 seconds" in caplog.text)
    match.ball()
    time.sleep(0.2)
    assert len(requests) == 1

    # When the pause ends, the ball that was waiting gets its line.
    monkeypatch.setattr(worker.ai, "_paused_until", 0.0)
    wait_until(lambda: jobs(match) == 0)
    assert [source for _, source in saved(match)] == ["basic", "ai"]
    assert "working again" in caplog.text


# Nothing made up

def test_a_made_up_line_is_not_stored(match, ai_on, caplog):
    ai_on(lambda _: said("Bat A drives through the covers for four!"))
    match.ball(runs_batter=4)
    wait_until(lambda: jobs(match) == 0)
    assert saved(match) == [("Bat A hits Bowl A for 4.", "basic")]
    assert "a detail that is not recorded" in caplog.text


def delivery(**fields):
    fields = {"runs_batter": 0, "extras": 0, "extra_type": None,
              "is_wicket": False, "dismissal": None, "free_hit": False,
              "batter": "Arjun Rao", "bowler": "Vikram Short",
              "dismissed_player": None, **fields}
    penalty = fields["extra_type"] in ("wide", "no_ball")
    return SimpleNamespace(
        total_runs=fields["runs_batter"] + fields["extras"] + penalty,
        **fields)


FOUR = {"runs_batter": 4}
OUT = {"is_wicket": True, "dismissal": "Caught",
       "dismissed_player": "Arjun Rao"}


@pytest.mark.parametrize("ball, line, problem", [
    (FOUR, "Four! Arjun Rao takes on Vikram Short and Chennai are 54/2.", None),
    (FOUR, "Rao hits Short to the boundary, and Chennai move to 54/2!", None),
    ({}, "Dot ball, Vikram Short keeps Arjun Rao quiet.", None),
    (OUT, "OUT! Arjun Rao is caught off Vikram Short.", None),
    (OUT, "Short strikes, and Rao is gone, caught!", None),
    ({"extra_type": "wide"}, "Wide from Short, and Chennai get a run.", None),
    (FOUR, "Four! Arjun Rao moves to 48.", "number"),
    (FOUR, "Four, his third in a row!", "number"),
    (FOUR, "Four! Rao is batting like Virat Kohli.", "name"),
    (FOUR, "A glorious cover drive for four!", "not recorded"),
    (FOUR, "Four, and the crowd goes wild!", "not recorded"),
    (FOUR, "Rao hits a six off Short!", "six"),
    ({}, "Rao finds the boundary off Short.", "boundary"),
    ({}, "Rao is out!", "wicket"),
    (OUT, "A dot ball from Short to Rao.", "missing"),
    (OUT, "Rao is out, bowled by Short!", "dismissal"),
    (FOUR, "Four! That brings up the fifty for Rao.", "number"),
    (FOUR, "Four! A milestone for Rao.", "milestone"),
    (FOUR, "Four, and Chennai win it!", "result"),
    ({}, "Free hit wasted by Rao.", "free hit"),
    ({"runs_batter": 1}, "No run from Rao.", "dot ball"),
    ({}, "Line one.\nLine two.", "short line"),
    ({}, "word " * 60, "short line"),
])
def test_checking_a_line(ball, line, problem):
    ball = delivery(**ball)
    found = find_problem(line, ball, {
        "what_happened": basic_line(ball), "batter": ball.batter,
        "bowler": ball.bowler, "batting_team": "Chennai",
        "score": "54/2 after 6.1 overs"})
    assert (problem in found) if problem else (found is None)


def facts_after(ball):
    with SessionLocal() as db:
        return ball_facts(db, db.get(Ball, ball["id"]))


def test_facts_about_milestones_the_chase_and_the_result(match):
    with SessionLocal() as db:
        db.get(Match, match.id).overs_limit = 2
        db.commit()
    for _ in range(9):
        ball = match.ball(runs_batter=6)
        assert ("milestone" in facts_after(ball)) == (ball["seq"] == 9)
    assert facts_after(ball)["milestone"] == "Bat A reaches 50"
    match.end_innings()

    chasing = {"innings": 2, "batter": "Bat B", "bowler": "Bowl B"}
    assert facts_after(match.ball(**chasing, runs_batter=1))["chase"] == (
        "54 runs needed from 11 balls, target 55")
    for _ in range(9):
        ball = match.ball(**chasing, runs_batter=6)
    facts = facts_after(ball)
    assert facts["innings_over"] == "target reached"
    assert facts["result"] == "Mumbai won by 10 wickets"
    assert "chase" not in facts


def test_nobody_is_blamed_for_an_unclear_run_out(match):
    match.ball(is_wicket=True, dismissal="Run out")
    assert saved(match) == [("One of the batters is out, run out.", "basic")]
