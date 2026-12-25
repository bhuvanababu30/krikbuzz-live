"""Two real server instances sharing one database."""
import json
import os
import socket
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from statistics import median

import httpx
import pytest
from websockets.sync.client import connect

from app.config import BACKEND_DIR
from databases import new_database


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@pytest.fixture
def servers(tmp_path):
    env = {
        **os.environ, "SIMULATOR_ENABLED": "true", "DEMO_OVERS": "1",
        "DEMO_INTERVAL_SECONDS": "0.5",
        "DATABASE_URL": new_database(tmp_path),
    }
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"],
                   cwd=BACKEND_DIR, env=env, check=True, capture_output=True)
    running = []

    def start():
        port = free_port()
        process = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "app.main:app",
             "--port", str(port), "--log-level", "warning"],
            cwd=BACKEND_DIR, env=env)
        running.append(process)
        for _ in range(150):
            try:
                httpx.get(f"http://127.0.0.1:{port}/api/health")
                return process, port
            except httpx.TransportError:
                time.sleep(0.2)
        raise AssertionError("The server did not start")

    yield start
    for process in running:
        process.kill()
        process.wait()


def test_one_simulator_and_takeover_after_a_crash(servers):
    first, first_port = servers()
    _, second_port = servers()
    both_running = datetime.now(timezone.utc) + timedelta(seconds=1)

    def watch(port, since):
        return connect(f"ws://127.0.0.1:{port}/ws?matchId=demo&since={since}")

    def next_ball(ws):
        return json.loads(ws.recv(timeout=10))

    def made_at(ball):
        return datetime.fromisoformat(ball["created_at"])

    with watch(first_port, 0) as a, watch(second_port, 0) as b:
        # Both servers show the same balls, though only one scores them.
        from_a = [next_ball(a) for _ in range(12)]
        from_b = [next_ball(b) for _ in range(12)]
        assert from_a == from_b
        assert [ball["seq"] for ball in from_a] == list(range(1, 13))

        # Skip the balls bowled before both servers were running.
        ball = from_b[-1]
        while made_at(ball) < both_running:
            ball = next_ball(b)

        # One simulator takes 1s over any two balls, two would take 0.5s. Use
        # the time each ball was made, as balls can arrive late in a burst,
        # and the median, so that one pause does not matter.
        balls = [ball] + [next_ball(b) for _ in range(12)]
        made = [made_at(ball) for ball in balls]
        two_balls = median(
            (later - earlier).total_seconds()
            for earlier, later in zip(made, made[2:]))
        assert two_balls > 0.8, f"two balls took {two_balls:.2f}s, expected 1s"
        last = balls[-1]["seq"]

        first.kill()
        after = [next_ball(b)["seq"] for _ in range(8)]
        assert after == list(range(last + 1, last + 9))
