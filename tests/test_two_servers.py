"""Two real server instances sharing one database."""
import json
import os
import socket
import subprocess
import sys
import time

import httpx
import pytest
from websockets.sync.client import connect

from app.config import BACKEND_DIR


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@pytest.fixture
def servers(tmp_path):
    env = {
        **os.environ, "SIMULATOR_ENABLED": "true", "DEMO_OVERS": "1",
        "DEMO_INTERVAL_SECONDS": "0.5",
        "DATABASE_URL": f"sqlite:///{(tmp_path / 'live.db').as_posix()}",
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

    def watch(port, since):
        return connect(f"ws://127.0.0.1:{port}/ws?matchId=demo&since={since}")

    def next_ball(ws):
        return json.loads(ws.recv(timeout=10))

    with watch(first_port, 0) as a, watch(second_port, 0) as b:
        # Both servers show the same balls, though only one scores them.
        from_a = [next_ball(a) for _ in range(12)]
        from_b = [next_ball(b) for _ in range(12)]
        assert from_a == from_b
        assert [ball["seq"] for ball in from_a] == list(range(1, 13))

        # Two simulators would bowl twice as many.
        begin, start_seq = time.monotonic(), next_ball(b)["seq"]
        while time.monotonic() - begin < 4:
            last = next_ball(b)["seq"]
        assert 6 <= last - start_seq <= 10

        first.kill()
        after = [next_ball(b)["seq"] for _ in range(8)]
        assert after == list(range(last + 1, last + 9))
