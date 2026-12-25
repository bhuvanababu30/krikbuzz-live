"""Innings, targets, results and demo cycles, through the real API."""
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError

from app.database import SessionLocal
from app.models import Match, Prediction, User
from app.services import scoring

OUT = {"is_wicket": True, "dismissal": "Bowled"}


@pytest.fixture
def short(match):
    """A match of one over per side."""
    response = match.client.put(
        f"/api/matches/{match.id}", json={"overs_limit": 1},
        headers=match.admin)
    assert response.json()["overs_limit"] == 1
    return match


def play(match, innings, *runs):
    for run in runs:
        match.ball(innings=innings, runs_batter=run)


# Ending an innings

def test_tenth_wicket_ends_the_innings(match):
    for _ in range(9):
        match.ball(**OUT)
    assert match.get("summary")["current_innings"] == 1

    match.ball(**OUT)
    summary = match.get("summary")
    assert summary["current_innings"] == 2
    assert summary["status"] == "live"
    assert summary["innings"][0]["wickets"] == 10
    assert summary["innings"][0]["end_reason"] == "all_out"

    assert match.post_ball(**OUT).status_code == 400
    assert match.get("score", innings=1)["wickets"] == 10


def test_overs_limit_counts_legal_balls_only(short):
    play(short, 1, 1, 1, 1, 1, 1)
    short.ball(extra_type="wide")
    short.ball(extra_type="no_ball", runs_batter=4)
    assert short.get("summary")["current_innings"] == 1

    # A bye is a legal ball, so it completes the over.
    short.ball(extra_type="bye", extras=2)
    summary = short.get("summary")
    assert summary["current_innings"] == 2
    assert summary["innings"][0]["end_reason"] == "overs_complete"
    assert summary["innings"][0]["runs"] == 13
    assert summary["innings"][0]["overs"] == "1.0"
    assert summary["target"] == 14
    assert short.post_ball(innings=1).status_code == 400


def test_wicket_on_a_wide_can_end_the_innings(match):
    for _ in range(9):
        match.ball(**OUT)
    match.ball(extra_type="wide", is_wicket=True, dismissal="Stumped")
    first = match.get("summary")["innings"][0]
    assert (first["wickets"], first["overs"], first["runs"]) == (10, "1.3", 1)
    assert first["completed"] is True


def test_default_and_invalid_overs_limits(client, admin, match):
    assert match.get("summary")["overs_limit"] == 20
    for value in (0, 51, None, "many"):
        response = client.put(f"/api/matches/{match.id}", headers=admin,
                              json={"overs_limit": value})
        assert response.status_code == 422


def test_overs_limit_is_fixed_after_the_first_ball(client, admin, short):
    short.ball()
    url = f"/api/matches/{short.id}"
    assert client.put(
        url, json={"overs_limit": 5}, headers=admin).status_code == 400
    # Sending the same value with another change is fine.
    assert client.put(url, json={"overs_limit": 1, "team1": "Delhi"},
                      headers=admin).status_code == 200


def test_first_ball_makes_an_upcoming_match_live(client, admin, match):
    client.put(f"/api/matches/{match.id}", json={"status": "upcoming"},
               headers=admin)
    match.ball()
    assert match.get("summary")["status"] == "live"


# The chase

def test_chase_progress_and_win(short):
    play(short, 1, 1, 1, 1, 1, 1, 1)
    summary = short.get("summary")
    assert (summary["target"], summary["runs_required"],
            summary["balls_remaining"], summary["result"]) == (7, 7, 6, None)

    short.ball(innings=2, **OUT)
    play(short, 2, 4)
    summary = short.get("summary")
    assert (summary["runs_required"], summary["balls_remaining"]) == (3, 4)

    play(short, 2, 6)
    summary = short.get("summary")
    assert summary["status"] == "completed"
    assert summary["result"] == "Mumbai won by 9 wickets"
    assert summary["innings"][1]["end_reason"] == "target_reached"
    # The whole six counts, even though only three were needed.
    assert summary["innings"][1]["runs"] == 10
    assert summary["runs_required"] is None
    assert short.post_ball(innings=2).status_code == 400


def test_winning_run_can_be_a_wide(short):
    play(short, 1, 0, 0, 0, 0, 0, 0)
    assert short.get("summary")["target"] == 1
    short.ball(innings=2, extra_type="wide")
    assert short.get("summary")["result"] == "Mumbai won by 10 wickets"


@pytest.mark.parametrize("chase, result", [
    ([1, 1, 1, 1, 1, 1], "Match tied"),
    ([1, 1, 1, 1, 0, 0], "Chennai won by 2 runs"),
    ([1, 1, 1, 1, 1, 2], "Mumbai won by 10 wickets"),
])
def test_last_ball_finishes(short, chase, result):
    play(short, 1, 1, 1, 1, 1, 1, 1)
    play(short, 2, *chase)
    summary = short.get("summary")
    assert (summary["status"], summary["result"]) == ("completed", result)


def test_all_out_in_the_chase(match):
    play(match, 1, 6)
    match.end_innings()
    for _ in range(10):
        match.ball(innings=2, **OUT)
    assert match.get("summary")["result"] == "Chennai won by 6 runs"


def test_admin_can_still_close_an_innings_early(match):
    play(match, 1, 4)
    assert match.end_innings()["current_innings"] == 2
    summary = match.get("summary")
    assert summary["target"] == 5
    assert summary["innings"][0]["completed"] is True
    assert summary["innings"][0]["end_reason"] is None

    assert match.end_innings()["status"] == "completed"
    assert match.get("summary")["result"] == "No result"


# Several requests at once

def test_parallel_balls_cannot_overrun_the_innings(client, admin, match):
    client.put(f"/api/matches/{match.id}", json={"overs_limit": 5},
               headers=admin)
    with ThreadPoolExecutor(40) as pool:
        codes = [r.status_code for r in pool.map(
            lambda _: match.post_ball(runs_batter=1), range(40))]
    assert (codes.count(201), codes.count(400)) == (30, 10)
    assert match.get("summary")["innings"][0]["overs"] == "5.0"
    # Rejected balls used no numbers.
    assert match.ball(innings=2)["seq"] == 31


def test_closing_an_innings_that_just_ended(short, monkeypatch):
    """The admin clicks "complete" as the last ball ends the innings."""
    play(short, 1, 0, 0, 0, 0, 0)
    real_lock = scoring.lock_match
    raced = []

    def lock_after_last_ball(db, match_id):
        if not raced:
            raced.append(True)
            db.rollback()
            short.ball()
        return real_lock(db, match_id)

    monkeypatch.setattr(scoring, "lock_match", lock_after_last_ball)
    response = short.client.post(
        f"/api/matches/{short.id}/complete-innings", headers=short.admin)
    assert response.status_code == 409
    assert short.get("summary")["status"] == "live"


# Demo cycles

@pytest.fixture
def demo(client, admin, short):
    """The `short` match helper, pointed at a new one-over demo match."""
    client.delete("/api/matches/demo?force=true", headers=admin)
    short.id = "demo"
    client.post("/api/matches", headers=admin, json={
        "id": "demo", "team1": "Chennai", "team2": "Mumbai",
        "status": "live", "overs_limit": 1,
    }).raise_for_status()
    return short


def next_cycle(match_id="demo"):
    with SessionLocal() as db:
        return scoring.start_next_cycle(db, match_id).cycle


def test_cycles_keep_scores_apart_and_sequence_increasing(demo):
    play(demo, 1, 1, 1, 1, 1, 1, 1)
    play(demo, 2, 6, 6)
    assert next_cycle() == 2

    # The new cycle starts clean.
    summary = demo.get("summary")
    assert (summary["cycle"], summary["status"], summary["target"]) == (
        2, "live", None)
    assert demo.get("score")["total_runs"] == 0
    assert demo.get("commentary") == []

    ball = demo.ball(runs_batter=4)
    assert (ball["cycle"], ball["seq"], ball["over_number"],
            ball["ball_in_over"]) == (2, 9, 0, 1)

    # Every view shows the current cycle, and can show the old one.
    for params, runs, faced in [({}, 4, 1), ({"cycle": 1}, 6, 6)]:
        assert demo.get("score", **params)["total_runs"] == runs
        assert len(demo.get("commentary", **params)) == faced
        batting = demo.get("batting-stats", batter="Bat A", **params)
        assert (batting["runs"], batting["balls_faced"]) == (runs, faced)
        bowling = demo.get("bowling-stats", bowler="Bowl A", **params)
        assert bowling["runs_conceded"] == runs

    old = demo.get("summary", cycle=1)
    assert old["status"] == "completed"
    assert old["result"] == "Mumbai won by 10 wickets"

    # Replay by sequence number runs straight across both cycles.
    balls = demo.get("balls", since=7)["balls"]
    assert [(b["seq"], b["cycle"]) for b in balls] == [(8, 1), (9, 2)]
    assert [b["seq"] for b in demo.get("balls", cycle=1, innings=2)["balls"]
            ] == [7, 8]


def test_many_cycles_have_no_sequence_gaps(demo):
    for cycle in range(1, 6):
        play(demo, 1, 0, 0, 0, 0, 0, 0)
        play(demo, 2, 1)
        assert next_cycle() == cycle + 1
    seqs = [ball["seq"] for ball in demo.get("balls")["balls"]]
    assert seqs == list(range(1, 36))


def test_unknown_cycle(client, fan, demo):
    for path in ("summary", "score", "commentary", "balls"):
        for cycle in (2, 99):
            url = f"/api/matches/demo/{path}?cycle={cycle}"
            assert client.get(url, headers=fan).status_code == 404


def test_replay_needs_a_finished_demo_match(demo, client, admin):
    with pytest.raises(HTTPException) as unfinished:
        next_cycle()
    assert unfinished.value.status_code == 400

    client.post("/api/matches", headers=admin, json={
        "id": "not-demo", "team1": "AA", "team2": "BB",
        "status": "completed"})
    with pytest.raises(HTTPException) as other:
        next_cycle("not-demo")
    assert "Only the demo" in other.value.detail


def test_only_one_replay_starts_when_two_are_asked_for(demo):
    play(demo, 1, 0, 0, 0, 0, 0, 0)
    play(demo, 2, 1)

    def attempt(_):
        try:
            return next_cycle()
        except HTTPException as error:
            return error.status_code

    with ThreadPoolExecutor(5) as pool:
        assert sorted(pool.map(attempt, range(5))) == [2, 400, 400, 400, 400]


def test_one_prediction_per_over_in_each_cycle(demo):
    with SessionLocal() as db:
        user_id = db.query(User.id).first()[0]

        def predict(cycle):
            db.add(Prediction(match_id="demo", user_id=user_id, cycle=cycle,
                              innings=1, over=1, bucket="0-5"))
            db.commit()

        predict(1)
        predict(2)
        with pytest.raises(IntegrityError):
            predict(2)


def test_other_matches_stay_on_cycle_one(match):
    match.ball()
    with SessionLocal() as db:
        assert db.get(Match, match.id).cycle == 1
