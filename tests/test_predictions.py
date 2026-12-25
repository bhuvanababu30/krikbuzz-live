import random
import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest

from app import simulator
from app.auth import create_access_token
from app.config import settings
from app.database import SessionLocal
from app.models import Ball, Prediction, User
from app.services import scoring
from app.services.prediction_rules import bucket_for, points_for

OUT = {"is_wicket": True, "dismissal": "Bowled"}


def new_fans(*names):
    """Create fans directly, because hashing many passwords is slow."""
    with SessionLocal() as db:
        users = [User(name=name, email=f"{uuid.uuid4().hex}@example.com",
                      hashed_password="unused") for name in names]
        db.add_all(users)
        db.commit()
        return [{"Authorization": f"Bearer {create_access_token(user.id)}"}
                for user in users]


@pytest.fixture
def asha():
    return new_fans("Asha")[0]


def predict(match, fan, over, bucket="0-5", innings=1):
    return match.client.post(
        f"/api/matches/{match.id}/predictions", headers=fan,
        json={"innings": innings, "over": over, "bucket": bucket})


def bowl(match, *runs, innings=1):
    for run in runs:
        match.ball(innings=innings, runs_batter=run)


def board(match, **params):
    return match.get("leaderboard", **params)["leaderboard"]


def points(match, **params):
    return {row["name"]: row["points"] for row in board(match, **params)}


def set_overs(match, overs):
    match.client.put(
        f"/api/matches/{match.id}", json={"overs_limit": overs},
        headers=match.admin).raise_for_status()


# The scoring table

@pytest.mark.parametrize("runs, bucket", [
    (0, "0-5"), (5, "0-5"), (6, "6-10"), (10, "6-10"), (11, "11+"),
    (36, "11+"),
])
def test_buckets(runs, bucket):
    assert bucket_for(runs) == bucket


@pytest.mark.parametrize("runs, expected", [
    (3, {"0-5": 10, "6-10": 3, "11+": 0}),
    (8, {"0-5": 3, "6-10": 10, "11+": 3}),
    (15, {"0-5": 0, "6-10": 3, "11+": 10}),
])
def test_points(runs, expected):
    assert {name: points_for(name, runs) for name in expected} == expected


# Who may predict, and what

def test_only_fans_can_predict(match, admin, asha):
    body = {"innings": 1, "over": 1, "bucket": "0-5"}
    url = f"/api/matches/{match.id}/predictions"
    assert match.client.post(url, json=body).status_code == 401
    refused = match.client.post(url, json=body, headers=admin)
    assert refused.status_code == 403
    assert board(match) == []

    saved = match.client.post(url, json=body, headers=asha)
    assert saved.status_code == 201
    assert saved.json() | {"id": 0} == {
        "id": 0, "match_id": match.id, "cycle": 1, "innings": 1, "over": 1,
        "bucket": "0-5", "points": 0, "scored": False}


@pytest.mark.parametrize("change", [
    {"bucket": "7-9"}, {"bucket": None}, {"over": 0}, {"over": -1},
    {"over": "x"}, {"innings": 0}, {"innings": 3},
])
def test_invalid_predictions(match, asha, change):
    body = {"innings": 1, "over": 1, "bucket": "0-5", **change}
    response = match.client.post(
        f"/api/matches/{match.id}/predictions", json=body, headers=asha)
    assert response.status_code == 422


def test_over_must_exist_in_the_current_innings(match, asha):
    assert predict(match, asha, 21).status_code == 400
    assert predict(match, asha, 1, innings=2).status_code == 400
    assert predict(match, asha, 20).status_code == 201


def test_unknown_match(client, fan):
    assert client.post(
        "/api/matches/missing/predictions", headers=fan,
        json={"innings": 1, "over": 1, "bucket": "0-5"}).status_code == 404
    assert client.get(
        "/api/matches/missing/leaderboard", headers=fan).status_code == 404


# Locking

def test_over_locks_with_its_first_ball(match, asha):
    ben, chitra = new_fans("Ben", "Chitra")
    assert predict(match, asha, 1).status_code == 201
    match.ball()
    assert predict(match, ben, 1).status_code == 409
    # Any later over is still open.
    assert predict(match, ben, 2).status_code == 201
    assert predict(match, ben, 7).status_code == 201

    bowl(match, 0, 0, 0, 0, 0)
    assert predict(match, chitra, 1).status_code == 409
    assert predict(match, chitra, 2).status_code == 201


@pytest.mark.parametrize("extra", ["wide", "no_ball"])
def test_a_wide_or_no_ball_also_locks_the_over(match, asha, extra):
    bowl(match, 0, 0, 0, 0, 0, 0)
    match.ball(extra_type=extra)
    assert predict(match, asha, 2).status_code == 409
    assert predict(match, asha, 3).status_code == 201


def test_predictions_race_the_first_ball(match):
    """Every accepted prediction was saved before the ball."""
    fans = new_fans(*[f"Fan {n}" for n in range(30)])
    with ThreadPoolExecutor(31) as pool:
        early = [pool.submit(predict, match, fan, 1) for fan in fans[:15]]
        ball = pool.submit(match.ball)
        late = [pool.submit(predict, match, fan, 1) for fan in fans[15:]]
        ball.result()
        codes = [future.result().status_code for future in early + late]
    assert set(codes) <= {201, 409}

    with SessionLocal() as db:
        saved = db.query(Prediction).filter(
            Prediction.match_id == match.id).all()
        first_ball = db.query(Ball).filter(Ball.match_id == match.id).one()
        assert len(saved) == codes.count(201)
        assert all(p.created_at <= first_ball.created_at for p in saved)


# One each

def test_one_prediction_per_over(match, asha):
    assert predict(match, asha, 1, "0-5").status_code == 201
    assert predict(match, asha, 1, "11+").status_code == 409
    assert predict(match, asha, 2, "11+").status_code == 201
    bowl(match, 0, 0, 0, 0, 0, 0)
    # The first answer was kept.
    assert points(match) == {"Asha": 10}


def test_parallel_duplicates_save_only_one(match, asha):
    with ThreadPoolExecutor(20) as pool:
        codes = [r.status_code for r in pool.map(
            lambda n: predict(match, asha, 1, ["0-5", "11+"][n % 2]),
            range(20))]
    assert (codes.count(201), codes.count(409)) == (1, 19)
    assert board(match)[0]["predictions"] == 1


# Scoring

def test_points_arrive_when_the_over_finishes(match):
    fans = new_fans("Low", "Middle", "High")
    for fan, bucket in zip(fans, ("0-5", "6-10", "11+")):
        assert predict(match, fan, 1, bucket).status_code == 201

    bowl(match, 1, 1, 1, 1, 1)
    assert points(match) == {"Low": 0, "Middle": 0, "High": 0}
    assert {row["scored"] for row in board(match)} == {0}
    bowl(match, 4)  # nine from the over
    assert points(match) == {"Low": 3, "Middle": 10, "High": 3}
    assert {row["scored"] for row in board(match)} == {1}

    # The next over does not change them.
    bowl(match, 6, 6, 6, 6, 6, 6)
    assert points(match) == {"Low": 3, "Middle": 10, "High": 3}


def test_extras_count_towards_the_over(match, asha):
    predict(match, asha, 1, "11+")
    match.ball(extra_type="wide", extras=4)
    match.ball(extra_type="no_ball", runs_batter=2)
    bowl(match, 0, 0, 0, 0, 0)
    assert points(match) == {"Asha": 0}
    match.ball(extra_type="leg_bye", extras=3)  # 5 + 3 + 3 = 11
    assert points(match) == {"Asha": 10}


def test_an_over_cut_short_by_the_innings_is_scored(match, asha):
    predict(match, asha, 1)
    predict(match, asha, 2)
    predict(match, asha, 3)
    for _ in range(10):  # all out after 1.4 overs
        match.ball(**OUT)
    # Over 3 was never bowled, so it earns nothing.
    row = board(match)[0]
    assert (row["points"], row["predictions"], row["scored"]) == (20, 3, 2)


# Innings and match changes

def test_innings_are_separate(match, asha):
    set_overs(match, 1)
    predict(match, asha, 1, "0-5")
    bowl(match, 6, 6, 0, 0, 0, 0)
    assert points(match) == {"Asha": 0}

    assert predict(match, asha, 1).status_code == 409  # innings 1 is over
    assert predict(match, asha, 1, "6-10", innings=2).status_code == 201
    bowl(match, 6, 6, innings=2)
    assert points(match) == {"Asha": 0}
    bowl(match, 1, innings=2)  # target reached after three balls: 13 runs
    assert points(match) == {"Asha": 3}
    assert match.get("summary")["status"] == "completed"
    assert predict(match, asha, 1, innings=2).status_code == 409


# Ranking

def test_ranking_and_ties(match):
    a, b, c, d = new_fans("Zoya", "Anil", "Meera", "Dev")
    for fan, first, second in [
        (a, "0-5", "0-5"), (b, "6-10", "0-5"), (c, "0-5", "6-10"),
        (d, "11+", "11+"),
    ]:
        predict(match, fan, 1, first)
        predict(match, fan, 2, second)
    bowl(match, *[0] * 12)
    rows = board(match)
    assert [(r["rank"], r["name"], r["points"], r["exact"]) for r in rows] == [
        (1, "Zoya", 20, 2), (2, "Anil", 13, 1), (2, "Meera", 13, 1),
        (4, "Dev", 0, 0)]
    assert [r["name"] for r in board(match, limit=2)] == ["Zoya", "Anil"]
    # Email addresses stay private.
    assert set(rows[0]) == {
        "rank", "user_id", "name", "points", "predictions", "scored", "exact"}


@pytest.mark.parametrize("limit", [0, 501])
def test_leaderboard_limit_is_checked(client, fan, match, limit):
    assert client.get(f"/api/matches/{match.id}/leaderboard?limit={limit}",
                      headers=fan).status_code == 422


def test_matches_do_not_share_points(client, admin, fan, match, asha):
    other = type(match)(client, admin, fan)
    for each in (match, other):
        predict(each, asha, 1)
    bowl(match, 0, 0, 0, 0, 0, 0)
    assert (points(match), points(other)) == ({"Asha": 10}, {"Asha": 0})


# The demo match

@pytest.fixture
def demo(client, admin, match):
    client.delete("/api/matches/demo?force=true", headers=admin)
    match.id = "demo"
    yield match
    with SessionLocal() as db:
        db.query(simulator.Simulation).update({"status": "finished"})
        db.commit()
    client.delete("/api/matches/demo?force=true", headers=admin)


def test_cycles_are_separate(client, admin, demo, asha):
    client.post("/api/matches", headers=admin, json={
        "id": "demo", "team1": "AA", "team2": "BB", "status": "live",
        "overs_limit": 2}).raise_for_status()
    predict(demo, asha, 1)
    predict(demo, asha, 2)
    bowl(demo, *[0] * 12)
    bowl(demo, 1, innings=2)
    assert points(demo) == {"Asha": 20}

    with SessionLocal() as db:
        scoring.start_next_cycle(db, "demo")
    assert board(demo) == []
    assert points(demo, cycle=1) == {"Asha": 20}
    assert client.get("/api/matches/demo/leaderboard?cycle=3",
                      headers=demo.fan).status_code == 404

    # The same over can be predicted again, and scores only this cycle.
    assert predict(demo, asha, 1, "11+").json()["cycle"] == 2
    bowl(demo, 6, 6, 0, 0, 0, 0)
    assert points(demo) == {"Asha": 10}
    assert points(demo, cycle=1) == {"Asha": 20}


def test_simulated_demo_scores_predictions(demo, monkeypatch):
    """Checks a whole simulated match against its saved balls."""
    monkeypatch.setattr(settings, "demo_overs", 3)
    simulator.ensure_demo()
    simulator.claim_matches("me")
    fans = dict(zip(("0-5", "6-10", "11+"), new_fans("L", "M", "H")))
    for over in (1, 2, 3):
        for bucket, fan in fans.items():
            assert predict(demo, fan, over, bucket).status_code == 201

    rng = random.Random(4)
    while demo.get("summary")["current_innings"] == 1:
        simulator.play_one_ball("demo", "me", rng)

    runs = {}
    for ball in demo.get("balls", innings=1)["balls"]:
        over = ball["over_number"] + 1
        runs[over] = runs.get(over, 0) + ball["total_runs"]
    assert points(demo) == {
        name: sum(points_for(bucket, total) for total in runs.values())
        for name, bucket in (("L", "0-5"), ("M", "6-10"), ("H", "11+"))}


def test_points_are_ready_when_the_ball_is_broadcast(match, asha):
    """So a fan's app can refresh the leaderboard on the over's last ball."""
    predict(match, asha, 1)
    with match.client.websocket_connect(
        f"/ws?matchId={match.id}&since=0"
    ) as ws:
        bowl(match, 0, 0, 0, 0, 0, 0)
        while ws.receive_json()["seq"] < 6:
            pass
        assert points(match) == {"Asha": 10}


# My own predictions

def test_fans_see_only_their_own_predictions(match, asha):
    [ravi] = new_fans("Ravi")
    predict(match, asha, 2, "11+")
    predict(match, asha, 1, "0-5")
    predict(match, ravi, 1, "6-10")
    bowl(match, 0, 0, 0, 0, 0, 1)

    def mine(fan, **params):
        return match.client.get(f"/api/matches/{match.id}/predictions",
                                headers=fan, params=params)

    body = mine(asha).json()
    assert (body["match_id"], body["cycle"]) == (match.id, 1)
    assert [(p["over"], p["bucket"], p["scored"], p["points"])
            for p in body["predictions"]] == [
        (1, "0-5", True, 10), (2, "11+", False, 0)]
    assert [p["points"] for p in mine(ravi).json()["predictions"]] == [3]
    assert mine(match.admin).json()["predictions"] == []
    assert mine(asha, cycle=2).status_code == 404
    assert match.client.get("/api/matches/missing/predictions",
                            headers=asha).status_code == 404


def test_the_website_can_read_how_long_to_wait(client):
    response = client.get("/api/health", headers={
        "Origin": settings.cors_origin_list[0]})
    assert response.headers["access-control-expose-headers"] == "Retry-After"
