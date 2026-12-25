"""Chat through the real API and WebSocket."""
import asyncio
import json
import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import httpx2
import pytest
from anthropic import AsyncAnthropic, DefaultAsyncHttpxClient
from sqlalchemy import inspect
from starlette.websockets import WebSocketDisconnect

from app import websocket_manager
from app.config import settings
from app.database import SessionLocal
from app.models import ChatAttempt, ChatMessage
from app.services import chat, moderation

ABUSE = "you idiot"


@pytest.fixture
def asha(make_fans):
    return make_fans("Asha")[0]


def post(match, fan, text="Great shot!"):
    return match.client.post(
        f"/api/matches/{match.id}/chat", json={"text": text}, headers=fan)


def history(match, **params):
    return match.get("chat", **params)["messages"]


def watch(match, query="since=0"):
    return match.client.websocket_connect(f"/ws?matchId={match.id}&{query}")


# Posting and storing

def test_only_fans_can_post(match, admin, asha):
    url = f"/api/matches/{match.id}/chat"
    assert match.client.post(url, json={"text": "Hi"}).status_code == 401
    assert post(match, admin).status_code == 403
    assert history(match) == []
    assert post(match, asha).status_code == 201


def test_message_is_stored(match, asha):
    body = post(match, asha, "  Great shot! 🏏  ").json()
    assert (body["chat_seq"], body["match_id"], body["user_name"],
            body["text"]) == (1, match.id, "Asha", "Great shot! 🏏")
    assert history(match) == [body]
    with SessionLocal() as db:
        saved = db.query(ChatMessage).filter(
            ChatMessage.match_id == match.id).one()
        assert (saved.text, saved.user_id) == (body["text"], body["user_id"])


@pytest.mark.parametrize("text", ["", "   ", "\u200b", "x" * 501, "a\x00b",
                                  None])
def test_invalid_text(match, asha, text):
    assert post(match, asha, text).status_code == 422
    assert history(match) == []


def test_unknown_match(client, asha):
    url = "/api/matches/missing/chat"
    assert client.post(
        url, json={"text": "Hi"}, headers=asha).status_code == 404
    assert client.get(url, headers=asha).status_code == 404


def test_history_is_the_newest_messages_in_order(match, asha):
    for number in range(5):
        post(match, asha, f"Message {number}")
    assert [m["text"] for m in history(match, limit=2)] == [
        "Message 3", "Message 4"]


def test_match_with_chat_needs_force_to_delete(match, admin, asha):
    post(match, asha)
    url = f"/api/matches/{match.id}"
    assert match.client.delete(url, headers=admin).status_code == 409
    assert match.client.delete(
        f"{url}?force=true", headers=admin).status_code == 200


# Live delivery

def test_everyone_watching_receives_chat(match, asha):
    with watch(match) as first, watch(match) as second:
        body = post(match, asha).json()
        for ws in (first, second):
            assert ws.receive_json() == {"type": "chat", **body}
    # Nothing private, and no `seq` that could be mistaken for a ball.
    assert set(body) == {"chat_seq", "match_id", "user_id", "user_name",
                         "text", "created_at"}


def test_balls_and_chat_share_a_connection(match, asha):
    with watch(match) as ws:
        match.ball()
        assert ws.receive_json()["type"] == "ball"
        post(match, asha)
        assert ws.receive_json()["type"] == "chat"
        match.ball()
        message = ws.receive_json()
        assert (message["type"], message["seq"]) == ("ball", 2)


def test_matches_are_isolated(client, admin, fan, match, asha):
    other = type(match)(client, admin, fan)
    with watch(match) as ws, watch(other) as other_ws:
        post(other, asha, "For the other match")
        post(match, asha, "For this match")
        assert ws.receive_json()["text"] == "For this match"
        assert other_ws.receive_json()["text"] == "For the other match"
    assert [m["text"] for m in history(match)] == ["For this match"]
    # Each match numbers its own chat.
    assert history(match)[0]["chat_seq"] == history(other)[0]["chat_seq"] == 1


def test_reconnecting_with_chat_since(match, asha):
    for number in range(1, 5):
        post(match, asha, f"Message {number}")
    with watch(match, "since=0&chatSince=2") as ws:
        assert [ws.receive_json()["chat_seq"] for _ in range(2)] == [3, 4]
        post(match, asha, "Live")
        assert ws.receive_json()["text"] == "Live"
    # Without chatSince, only new chat arrives.
    with watch(match) as ws:
        match.ball()
        assert ws.receive_json()["type"] == "ball"


def test_bad_chat_since(match):
    with watch(match, "since=0&chatSince=x") as ws:
        with pytest.raises(WebSocketDisconnect) as closed:
            ws.receive_json()
    assert closed.value.code == 4400


def test_a_watcher_leaving_does_not_stop_chat(match, asha):
    with watch(match) as staying:
        with watch(match) as leaving:
            post(match, asha, "One")
            assert leaving.receive_json()["text"] == "One"
        post(match, asha, "Two")
        assert [staying.receive_json()["text"] for _ in range(2)] == [
            "One", "Two"]


def test_parallel_chat_and_balls_arrive_complete(
    match, make_fans, monkeypatch
):
    """Even when a slow watcher can only hold one waiting message."""
    monkeypatch.setattr(websocket_manager, "QUEUE_SIZE", 1)
    fans = make_fans(*[f"Fan {n}" for n in range(30)])
    with watch(match) as ws, ThreadPoolExecutor(12) as pool:
        jobs = [pool.submit(post, match, fan, "Hi") for fan in fans]
        jobs += [pool.submit(match.post_ball) for _ in range(20)]
        assert {job.result().status_code for job in jobs} == {201}
        received = [ws.receive_json() for _ in range(50)]
    assert [m["seq"] for m in received if m["type"] == "ball"] == list(
        range(1, 21))
    assert [m["chat_seq"] for m in received if m["type"] == "chat"] == list(
        range(1, 31))


# Rate limit

def test_sixth_message_is_refused(match, asha, make_fans):
    assert [post(match, asha).status_code for _ in range(6)] == [201] * 5 + [
        429]
    refused = post(match, asha)
    assert 1 <= int(refused.headers["Retry-After"]) <= 10
    assert len(history(match)) == 5
    # Other fans are not affected.
    assert post(match, make_fans("Ben")[0]).status_code == 201


def test_limit_ends_after_ten_seconds(match, asha, monkeypatch):
    start = chat.now_ms()
    clock = [start]
    monkeypatch.setattr(chat, "now_ms", lambda: clock[0])
    for offset in (0, 1000, 2000, 3000, 4000):
        clock[0] = start + offset
        assert post(match, asha).status_code == 201
    clock[0] = start + 9_999
    assert post(match, asha).status_code == 429
    clock[0] = start + 10_000  # the first one is now ten seconds old
    assert post(match, asha).status_code == 201
    assert post(match, asha).status_code == 429


def test_limit_cannot_be_avoided(client, admin, fan, match):
    """By reconnecting, logging in again, or changing match."""
    login = {"email": f"{match.id}@example.com", "password": "password"}
    token = client.post(
        "/api/auth/signup", json={**login, "name": "Sly"}).json()["token"]
    for _ in range(5):
        with watch(match):
            assert post(match, {
                "Authorization": f"Bearer {token}"}).status_code == 201

    again = client.post("/api/auth/login", json=login).json()["token"]
    fresh = {"Authorization": f"Bearer {again}"}
    assert post(match, fresh).status_code == 429
    assert post(type(match)(client, admin, fan), fresh).status_code == 429


def test_parallel_messages_cannot_beat_the_limit(match, asha):
    with ThreadPoolExecutor(20) as pool:
        codes = [r.status_code for r in pool.map(
            lambda _: post(match, asha), range(20))]
    assert (codes.count(201), codes.count(429)) == (5, 15)


def test_rejected_messages_use_up_the_limit(match, asha):
    for _ in range(5):
        assert post(match, asha, ABUSE).status_code == 422
    assert post(match, asha).status_code == 429


# Moderation

def test_abuse_is_not_stored_or_broadcast(match, asha):
    with watch(match) as ws:
        blocked = post(match, asha, ABUSE)
        assert blocked.status_code == 422
        assert "blocked" in blocked.json()["detail"]
        post(match, asha, "Well played")
        # The first thing anyone sees is the clean message, numbered 1.
        message = ws.receive_json()
    assert (message["text"], message["chat_seq"]) == ("Well played", 1)
    assert [m["text"] for m in history(match)] == ["Well played"]
    # Only the time of each attempt is kept, never its text.
    assert set(inspect(ChatAttempt).columns.keys()) == {
        "id", "user_id", "at_ms"}


def ai_answer(allowed=True, category="none", stop_reason="end_turn",
              text=None):
    if text is None:
        text = json.dumps({"allowed": allowed, "category": category})
    return httpx2.Response(200, json={
        "id": "msg_test", "type": "message", "role": "assistant",
        "model": "claude-haiku-5-5", "stop_reason": stop_reason,
        "stop_sequence": None, "content": [{"type": "text", "text": text}],
        "usage": {"input_tokens": 1, "output_tokens": 1}})


@pytest.fixture
def ai(monkeypatch):
    """Turn on AI moderation. The real SDK runs, but `reply` answers it."""
    requests = []

    def use(reply):
        async def handle(request):
            requests.append(json.loads(request.content))
            result = reply()
            if asyncio.iscoroutine(result):
                result = await result
            if isinstance(result, Exception):
                raise result
            return result

        client = AsyncAnthropic(
            api_key="test-key-value", max_retries=0,
            http_client=DefaultAsyncHttpxClient(
                transport=httpx2.MockTransport(handle)))
        moderator = moderation.Moderator(client)
        monkeypatch.setattr("app.routes.chat_route.moderator", moderator)
        return requests

    return use


def test_ai_blocks_what_the_filter_misses(match, asha, ai):
    requests = ai(lambda: ai_answer(False, "harassment"))
    assert post(match, asha, "Subtle but nasty").status_code == 422
    assert history(match) == []

    [request] = requests
    assert request["model"] == settings.ai_moderation_model
    assert json.loads(request["messages"][0]["content"]) == {
        "chat_message": "Subtle but nasty"}
    # The fan's identity is not sent to the AI service.
    assert "Asha" not in json.dumps(request)


def test_ai_allows(match, asha, ai):
    ai(lambda: ai_answer())
    assert post(match, asha).status_code == 201


def test_filter_runs_before_the_ai(match, asha, ai):
    requests = ai(lambda: ai_answer())
    assert post(match, asha, ABUSE).status_code == 422
    assert requests == []


def error(status):
    return httpx2.Response(status, json={
        "type": "error", "error": {"type": "api_error", "message": "no"}})


async def hang():
    await asyncio.sleep(30)


@pytest.mark.parametrize("reply, reason", [
    (lambda: error(401), "API key was rejected"),
    (lambda: error(429), "rate limited"),
    (lambda: error(400), "HTTP 400"),
    (lambda: error(529), "HTTP 529"),
    (lambda: httpx2.ConnectError("down"), "could not connect"),
    (lambda: hang(), "timed out"),
    (lambda: ai_answer(text="not json"), "could not be read"),
    (lambda: ai_answer(text='{"allowed": tr', stop_reason="max_tokens"),
     "no answer|could not be read"),
    (lambda: ai_answer(stop_reason="refusal"), "no answer: refusal"),
])
def test_ai_failure_falls_back_to_the_filter(
    match, asha, ai, caplog, monkeypatch, reply, reason
):
    monkeypatch.setattr(settings, "ai_moderation_timeout_seconds", 0.3)
    ai(reply)
    assert post(match, asha, "Quite a secret message").status_code == 201
    assert post(match, asha, ABUSE).status_code == 422

    [record] = [r for r in caplog.records if "failed" in r.message]
    assert record.levelno == logging.WARNING
    assert any(part in record.message for part in reason.split("|"))
    assert "Fell back to the word filter" in record.message
    # Logs never hold the message or the key.
    assert "secret message" not in caplog.text
    assert "test-key-value" not in caplog.text


def test_ai_is_paused_after_repeated_failures(
    match, asha, ai, caplog, monkeypatch
):
    replies = [error(500), error(500), error(500), ai_answer()]
    requests = ai(lambda: replies.pop(0))
    for _ in range(4):
        assert post(match, asha).status_code == 201
    assert len(requests) == 3  # the fourth message did not wait for the AI
    assert "paused for 30 seconds" in caplog.text

    later = time.monotonic() + 31
    monkeypatch.setattr(moderation.time, "monotonic", lambda: later)
    assert post(match, asha).status_code == 201
    assert len(requests) == 4
    assert "working again" in caplog.text


def test_pause_is_logged_once_when_many_messages_fail_together(ai, caplog):
    ai(lambda: error(500))
    from app.routes.chat_route import moderator

    async def many():
        return await asyncio.gather(*(moderator.allows("Hi") for _ in range(9)))

    assert asyncio.run(many()) == [True] * 9
    assert caplog.text.count("paused for 30 seconds") == 1


def test_missing_key_is_logged(caplog):
    moderator = moderation.Moderator()
    moderator.start()
    assert "ANTHROPIC_API_KEY is not set" in caplog.text
    assert asyncio.run(moderator.allows("Hello")) is True
    assert asyncio.run(moderator.allows(ABUSE)) is False


def test_slow_moderation_does_not_delay_balls(match, make_fans, ai):
    """More fans wait for the AI than there are threads or connections."""
    waiting, release = threading.Semaphore(0), threading.Event()

    async def slow():
        waiting.release()
        while not release.is_set():
            await asyncio.sleep(0.02)
        return ai_answer()

    ai(slow)
    fans = make_fans(*[f"Fan {n}" for n in range(60)])
    with ThreadPoolExecutor(60) as pool, watch(match) as ws:
        posts = [pool.submit(post, match, fan) for fan in fans]
        try:
            for _ in fans:
                assert waiting.acquire(timeout=20)
            for number in range(1, 6):
                started = time.monotonic()
                match.ball()
                assert ws.receive_json()["seq"] == number
                assert time.monotonic() - started < 1
            assert not any(future.done() for future in posts)
        finally:
            release.set()
        assert {future.result().status_code for future in posts} == {201}
