"""The WebSocket feed: replay, live balls and the join between them."""
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pytest
from starlette.websockets import WebSocketDisconnect

from app import websocket_manager
from app.database import SessionLocal
from app.schemas import BallCreate
from app.services import scoring


@pytest.fixture
def watch(client):
    def connect(match_id, since=None):
        query = f"matchId={match_id}"
        if since is not None:
            query += f"&since={since}"
        # No login is sent: watching is public.
        return client.websocket_connect(f"/ws?{query}")
    return connect


def receive(ws, count):
    return [ws.receive_json() for _ in range(count)]


def seqs(messages):
    return [message["seq"] for message in messages]


def test_live_ball_reaches_an_anonymous_watcher(match, watch):
    with watch(match.id, 0) as ws:
        match.ball(runs_batter=4)
        message = ws.receive_json()
    assert message["type"] == "ball"
    assert type(message["seq"]) is int
    assert (message["seq"], message["match_id"], message["total_runs"]) == (
        1, match.id, 4)
    assert message["created_at"].endswith("+00:00")


def test_replay_then_live(match, watch):
    for _ in range(5):
        match.ball()
    with watch(match.id, 2) as ws:
        assert seqs(receive(ws, 3)) == [3, 4, 5]
        match.ball()
        assert ws.receive_json()["seq"] == 6


def test_reconnecting_catches_up(match, watch):
    with watch(match.id, 0) as ws:
        match.ball()
        last = ws.receive_json()["seq"]
    for _ in range(4):
        match.ball()
    with watch(match.id, last) as ws:
        assert seqs(receive(ws, 4)) == [2, 3, 4, 5]


@pytest.mark.parametrize("since", [None, 3, 999])
def test_nothing_missed_means_live_only(match, watch, since):
    for _ in range(3):
        match.ball()
    with watch(match.id, since) as ws:
        # Prove the watcher has joined before the next ball is bowled.
        while match.id not in websocket_manager.hub._feeds:
            time.sleep(0.01)
        match.ball()
        assert ws.receive_json()["seq"] == 4


def test_replay_longer_than_one_page(match, watch, monkeypatch):
    monkeypatch.setattr(websocket_manager, "REPLAY_PAGE", 3)
    for _ in range(10):
        match.ball()
    with watch(match.id, 0) as ws:
        assert seqs(receive(ws, 10)) == list(range(1, 11))


def test_matches_are_isolated(client, admin, fan, match, watch):
    other = type(match)(client, admin, fan)
    with watch(match.id, 0) as ws, watch(other.id, 0) as other_ws:
        other.ball(batter="Other")
        match.ball(batter="Mine")
        assert ws.receive_json()["batter"] == "Mine"
        assert other_ws.receive_json()["batter"] == "Other"
        # The next message on each is its own second ball, nothing extra.
        match.ball()
        other.ball()
        for socket, match_id in ((ws, match.id), (other_ws, other.id)):
            message = socket.receive_json()
            assert (message["match_id"], message["seq"]) == (match_id, 2)


@pytest.mark.parametrize("query, code", [
    ("matchId=missing&since=0", 4404), ("since=0", 4400),
    ("matchId=x&since=-1", 4400), ("matchId=x&since=abc", 4400),
    ("matchId=x&since=" + "9" * 30, 4400),
])
def test_bad_requests_are_closed_with_a_reason(client, query, code):
    with client.websocket_connect(f"/ws?{query}") as ws:
        with pytest.raises(WebSocketDisconnect) as closed:
            ws.receive_json()
    assert closed.value.code == code


def test_joining_while_balls_are_being_bowled(match, watch):
    """The replay-to-live join, attempted 20 times during heavy scoring."""
    total, started = 60, threading.Event()
    for _ in range(5):
        match.ball()

    def bowl(number):
        if number == 5:
            started.set()
        match.ball()

    def watcher(number):
        started.wait()
        since = number % 6
        with watch(match.id, since) as ws:
            return since, seqs(receive(ws, total - since))

    with ThreadPoolExecutor(25) as pool:
        watchers = [pool.submit(watcher, n) for n in range(20)]
        list(pool.map(bowl, range(5, total)))
        for future in watchers:
            since, received = future.result(timeout=30)
            assert received == list(range(since + 1, total + 1))


def test_balls_from_another_process_and_a_full_queue(
    match, watch, monkeypatch
):
    """Balls saved without `notify`, and faster than the queue can hold."""
    monkeypatch.setattr(websocket_manager, "QUEUE_SIZE", 1)
    match.ball()
    with watch(match.id, 0) as ws:
        assert ws.receive_json()["seq"] == 1
        with SessionLocal() as db:
            row = scoring.lock_match(db, match.id)
            for _ in range(20):
                scoring.add_ball(db, row, BallCreate(
                    innings=1, batter="A", bowler="B"))
                db.flush()
            db.commit()
        assert seqs(receive(ws, 20)) == list(range(2, 22))


def test_deleted_match_closes_the_feed(client, admin, match, watch):
    match.ball()
    with watch(match.id, 0) as ws:
        ws.receive_json()
        client.delete(f"/api/matches/{match.id}?force=true", headers=admin)
        with pytest.raises(WebSocketDisconnect) as closed:
            ws.receive_json()
    assert closed.value.code == 4409


def test_connections_are_forgotten_when_they_close(match, watch):
    for _ in range(20):
        with watch(match.id, 0) as ws:
            match.ball()
            ws.receive_json()
    deadline = time.monotonic() + 5
    while match.id in websocket_manager.hub._feeds:
        assert time.monotonic() < deadline, "a closed watcher was kept"
        time.sleep(0.05)


def test_one_watcher_leaving_does_not_affect_others(match, watch):
    with watch(match.id, 0) as staying:
        with watch(match.id, 0) as leaving:
            match.ball()
            assert leaving.receive_json()["seq"] == 1
        match.ball()
        assert seqs(receive(staying, 2)) == [1, 2]
