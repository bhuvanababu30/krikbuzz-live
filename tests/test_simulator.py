import asyncio
import random

import pytest

from app import simulator
from app.config import settings
from app.database import SessionLocal
from app.models import Ball, Match, Simulation


@pytest.fixture(autouse=True)
def simulator_on(client, admin, monkeypatch):
    """Enable the endpoints. Tests play the balls, not a background task."""
    def remove_demo():
        client.delete("/api/matches/demo?force=true", headers=admin)

    remove_demo()
    monkeypatch.setattr(settings, "simulator_enabled", True)
    monkeypatch.setattr(settings, "demo_overs", 1)
    yield
    monkeypatch.setattr(settings, "simulator_enabled", False)
    with SessionLocal() as db:  # leave nothing for the next test to claim
        db.query(Simulation).update({"status": "finished"})
        db.commit()
    remove_demo()


def simulate(match, **body):
    return match.client.post(f"/api/matches/{match.id}/simulate",
                             json=body, headers=match.admin)


def status_of(match):
    return match.client.get(
        f"/api/matches/{match.id}/simulate", headers=match.admin).json()


def play(match_id, owner, count=1, seed=1):
    rng = random.Random(seed)
    return [simulator.play_one_ball(match_id, owner, rng)
            for _ in range(count)]


def balls_of(match_id):
    with SessionLocal() as db:
        return [(b.seq, b.cycle, b.innings) for b in db.query(Ball).filter(
            Ball.match_id == match_id).order_by(Ball.seq)]


# The demo match

def test_demo_is_created_once(client, fan):
    for _ in range(3):
        simulator.ensure_demo()
    demo = client.get("/api/matches/demo", headers=fan).json()
    assert (demo["status"], demo["cycle"]) == ("live", 1)
    players = client.get("/api/matches/demo/lineups", headers=fan).json()
    assert len(players["team1"]) == len(players["team2"]) == 11


def test_demo_replays_with_increasing_sequence():
    simulator.ensure_demo()
    assert simulator.claim_matches("me") == ["demo"]
    assert None not in play("demo", "me", 80)

    balls = balls_of("demo")
    assert [seq for seq, _, _ in balls] == list(range(1, 81))
    stages = [(cycle, innings) for _, cycle, innings in balls]
    assert stages == sorted(stages)
    last_cycle = stages[-1][0]
    assert last_cycle >= 3
    # Every finished cycle had both innings.
    for cycle in range(1, last_cycle):
        assert {(cycle, 1), (cycle, 2)} <= set(stages)


def test_demo_scored_by_hand_is_kept_and_replaced(client, admin):
    client.post("/api/matches", headers=admin, json={
        "id": "demo", "team1": "Old", "team2": "Older", "status": "live"})
    client.post("/api/matches/demo/balls", headers=admin, json={
        "innings": 1, "batter": "X", "bowler": "Y"}).raise_for_status()
    simulator.ensure_demo()
    simulator.claim_matches("me")
    play("demo", "me")
    assert balls_of("demo") == [(1, 1, 1), (2, 2, 1)]


# Only one scorer

def test_only_the_lease_holder_can_score(monkeypatch):
    simulator.ensure_demo()
    assert simulator.claim_matches("first") == ["demo"]
    assert simulator.claim_matches("second") == []
    with pytest.raises(simulator.LeaseLost):
        play("demo", "second")

    # The first process stalls, and the second takes over.
    now = simulator.now_ms()
    monkeypatch.setattr(simulator, "now_ms", lambda: now + 5000)
    assert simulator.claim_matches("second") == ["demo"]
    play("demo", "second")
    with pytest.raises(simulator.LeaseLost):
        play("demo", "first")
    assert len(balls_of("demo")) == 1


def test_release_lets_another_process_start_at_once():
    simulator.ensure_demo()
    simulator.claim_matches("first")
    simulator.release("first")
    assert simulator.claim_matches("second") == ["demo"]


# The admin endpoint

def test_simulate_plays_the_requested_balls(match):
    response = simulate(match, balls=3, interval_seconds=0.5)
    assert response.status_code == 202
    assert response.json()["status"] == "running"
    simulator.claim_matches("me")
    assert play(match.id, "me", 3) == [0.5, 0.5, None]
    assert status_of(match)["status"] == "finished"
    assert len(balls_of(match.id)) == 3
    # It can be continued later.
    assert simulate(match, balls=1).status_code == 202


def test_simulate_without_a_body_plays_to_the_end(match):
    match.client.put(f"/api/matches/{match.id}", json={"overs_limit": 1},
                     headers=match.admin)
    response = match.client.post(
        f"/api/matches/{match.id}/simulate", headers=match.admin)
    assert response.status_code == 202
    simulator.claim_matches("me")
    rng = random.Random(3)
    while simulator.play_one_ball(match.id, "me", rng) is not None:
        pass
    assert match.get("summary")["result"]
    assert simulate(match).status_code == 400


def test_simulation_keeps_registered_line_ups(match, admin):
    url = f"/api/matches/{match.id}/lineups"
    teams = {f"team{team}": [
        {"name": f"{side}{n}", "is_bowler": n < 6} for n in range(1, 12)]
        for team, side in ((1, "Kochi "), (2, "Pune "))}
    match.client.put(url, json=teams, headers=admin).raise_for_status()
    simulate(match, balls=3).raise_for_status()
    simulator.claim_matches("me")
    play(match.id, "me", 3)
    assert match.client.get(url, headers=admin).json() == teams
    balls = match.get("balls")["balls"]
    assert len(balls) == 3
    assert {ball["batter"][:6] for ball in balls} == {"Kochi "}
    assert {ball["bowler"] for ball in balls} <= {f"Pune {n}" for n in range(1, 6)}


def test_conflicts_are_refused(match, admin):
    assert simulate(match).status_code == 202
    assert simulate(match).status_code == 409
    url = f"/api/matches/{match.id}"
    client = match.client
    assert match.post_ball().status_code == 409
    assert client.put(
        url, json={"team1": "New"}, headers=admin).status_code == 409
    assert client.post(
        f"{url}/complete-innings", headers=admin).status_code == 409
    assert client.delete(
        f"{url}?force=true", headers=admin).status_code == 409

    # Stopping hands control back, and the simulator cannot carry on.
    simulator.claim_matches("me")
    assert client.delete(f"{url}/simulate", headers=admin).status_code == 200
    with pytest.raises(simulator.LeaseLost):
        play(match.id, "me")
    assert client.delete(f"{url}/simulate", headers=admin).status_code == 409


def test_demo_cannot_be_started_twice_or_stopped(client, admin):
    simulator.ensure_demo()
    url = "/api/matches/demo/simulate"
    response = client.post(url, headers=admin)
    assert response.status_code == 200
    assert response.json()["already_running"] is True
    assert client.delete(url, headers=admin).status_code == 400


def test_simulate_validation(client, admin, match):
    for body in ({"balls": 0}, {"balls": 5000}, {"interval_seconds": 0}):
        assert simulate(match, **body).status_code == 422
    assert client.post(
        "/api/matches/missing/simulate", headers=admin).status_code == 404
    match.ball()  # scored by hand, with no line-ups
    assert simulate(match).status_code == 409


def test_simulate_when_turned_off(match, monkeypatch):
    monkeypatch.setattr(settings, "simulator_enabled", False)
    assert simulate(match).status_code == 503


# Errors

def test_errors_do_not_escape(client, match, monkeypatch):
    """A broken generator fails the match, and moves the demo on."""
    simulate(match).raise_for_status()

    def broken(**_):
        raise RuntimeError("generator broke")

    monkeypatch.setattr(simulator, "next_ball", broken)
    monkeypatch.setattr(simulator, "RETRY_SECONDS", 0.01)

    async def run_for_a_while():
        background = simulator.Simulator()
        background.start()
        for _ in range(100):
            await asyncio.sleep(0.1)
            with SessionLocal() as db:
                demo = db.get(Match, "demo")
                if demo and demo.cycle > 1 and db.get(
                    Simulation, match.id
                ).status == "failed":
                    break
        assert not background._supervisor.done()
        await background.stop()

    asyncio.run(run_for_a_while())
    assert status_of(match)["status"] == "failed"
    assert status_of(match)["error"] == "RuntimeError"
    with SessionLocal() as db:
        assert db.get(Match, "demo").cycle > 1
        assert db.get(Simulation, "demo").status == "running"
    assert client.get("/api/health").status_code == 200
