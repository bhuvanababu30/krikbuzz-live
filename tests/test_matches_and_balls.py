import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest

from app.database import SessionLocal
from app.models import Ball


def create(client, admin, **changes):
    body = {"id": f"M_{uuid.uuid4().hex[:8]}", "team1": "Chennai",
            "team2": "Mumbai", **changes}
    return client.post("/api/matches", json=body, headers=admin)


# API contract

@pytest.mark.parametrize("path", ["/api/matches", "/api/matches/"])
def test_match_list_does_not_redirect(client, fan, match, path):
    response = client.get(path, headers=fan, follow_redirects=False)
    assert response.status_code == 200
    assert match.id in [item["id"] for item in response.json()]


def test_balls_since(match):
    for _ in range(3):
        match.ball()
    match.end_innings()
    for _ in range(2):
        match.ball(innings=2)

    def seqs(**params):
        body = match.get("balls", **params)
        assert set(body) == {"balls"}
        return [ball["seq"] for ball in body["balls"]]

    assert seqs() == [1, 2, 3, 4, 5]
    assert seqs(since=2) == [3, 4, 5]
    assert seqs(since=5) == []
    assert seqs(innings=1) == [1, 2, 3]
    assert seqs(innings=2) == [4, 5]


@pytest.mark.parametrize("query", ["since=-1", "since=abc", "innings=3"])
def test_balls_bad_query(client, fan, match, query):
    url = f"/api/matches/{match.id}/balls?{query}"
    assert client.get(url, headers=fan).status_code == 422


def test_scorecard_data_for_both_innings(match):
    """The dashboard finds its players here. Innings 2 used to be missing."""
    match.ball(batter="First Bat", bowler="First Bowl", runs_batter=4)
    match.end_innings()
    match.ball(innings=2, batter="Second Bat", bowler="Second Bowl",
               runs_batter=6)

    for innings, name, runs in [(1, "First", 4), (2, "Second", 6)]:
        balls = match.get("balls", innings=innings)["balls"]
        assert [ball["batter"] for ball in balls] == [f"{name} Bat"]
        batting = match.get(
            "batting-stats", innings=innings, batter=f"{name} Bat")
        bowling = match.get(
            "bowling-stats", innings=innings, bowler=f"{name} Bowl")
        assert batting["runs"] == bowling["runs_conceded"] == runs


# Validation

@pytest.mark.parametrize("changes", [
    {"status": "banana"}, {"id": "has space"}, {"id": "a/b"},
    {"team1": "  "}, {"current_innings": 3},
])
def test_invalid_match(client, admin, changes):
    assert create(client, admin, **changes).status_code == 422


def test_match_status_ignores_case(client, admin):
    assert create(client, admin, status="LIVE").json()["status"] == "live"


@pytest.mark.parametrize("body", [
    {"status": "banana"}, {"team1": None}, {"current_innings": None},
])
def test_invalid_match_update(client, admin, match, body):
    response = client.put(
        f"/api/matches/{match.id}", json=body, headers=admin)
    assert response.status_code == 422


@pytest.mark.parametrize("fields", [
    {"batter": "   "},
    {"runs_batter": 7}, {"runs_batter": -1},
    {"extras": 1},
    {"extra_type": "bye"}, {"extra_type": "bye", "extras": 999},
    {"extra_type": "wide", "runs_batter": 1},
    {"extra_type": "leg_bye", "extras": 1, "runs_batter": 1},
    {"is_wicket": True}, {"dismissal": "Bowled"},
    {"is_wicket": True, "dismissal": "abducted"},
    {"is_wicket": True, "dismissal": "Bowled", "extra_type": "wide"},
    {"is_wicket": True, "dismissal": "Caught", "extra_type": "no_ball"},
    {"is_wicket": True, "dismissal": "LBW", "extra_type": "leg_bye",
     "extras": 1},
    {"is_wicket": True, "dismissal": "Bowled", "runs_batter": 4},
])
def test_invalid_ball_is_rejected_without_using_a_number(match, fields):
    assert match.post_ball(**fields).status_code == 422
    assert match.ball()["seq"] == 1


@pytest.mark.parametrize("fields", [
    {"dismissal": "Stumped", "extra_type": "wide"},
    {"dismissal": "Run out", "extra_type": "no_ball", "runs_batter": 1},
    {"dismissal": "Run out", "extra_type": "bye", "extras": 1},
    {"dismissal": "Run out", "runs_batter": 2},
    {"dismissal": "caught_and_bowled"}, {"dismissal": "Hit wicket"},
])
def test_valid_wickets(match, fields):
    assert match.ball(is_wicket=True, **fields)["is_wicket"] is True


# Concurrency

def test_parallel_balls_are_all_saved_in_order(match):
    count = 50
    with ThreadPoolExecutor(count) as pool:
        responses = list(pool.map(
            lambda _: match.post_ball(runs_batter=1), range(count)))

    assert [r.status_code for r in responses] == [201] * count

    balls = match.get("balls")["balls"]
    assert [ball["seq"] for ball in balls] == list(range(1, count + 1))
    # Over positions are also correct, not only the sequence numbers.
    assert [(b["over_number"], b["ball_in_over"]) for b in balls] == [
        (n // 6, n % 6 + 1) for n in range(count)
    ]
    assert match.get("score")["total_runs"] == count


def test_rejected_ball_leaves_no_gap(match):
    match.ball()
    assert match.post_ball(innings=2).status_code == 400
    assert match.ball()["seq"] == 2


# Deleting

def test_match_with_history_needs_force(client, admin, match):
    match.ball()
    url = f"/api/matches/{match.id}"
    assert client.delete(url, headers=admin).status_code == 409
    assert len(match.get("balls")["balls"]) == 1

    assert client.delete(
        url, params={"force": True}, headers=admin).status_code == 200
    with SessionLocal() as db:
        assert db.query(Ball).filter(Ball.match_id == match.id).count() == 0


def test_empty_match_can_be_deleted(client, admin, match):
    response = client.delete(f"/api/matches/{match.id}", headers=admin)
    assert response.status_code == 200
