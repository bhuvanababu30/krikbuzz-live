"""Sends every ball to everyone watching, in order, without gaps.

The database is the only source of truth. Each server process has one
MatchFeed per watched match, which reads newly saved balls and hands them to
its watchers. Because it reads the database, it also sees balls saved by
another server process.

A watcher's messages come from two places: the database (balls missed before
connecting) and the live feed. `LiveHub._send` joins them using sequence
numbers, which have no gaps within a match:
  - already sent         -> skip it, so nothing is repeated
  - next number          -> send it
  - a number was skipped -> read the missing balls from the database first

Chat uses the same connection and the same method, with its own numbers
(`chat_seq`). Waiting balls are always sent before chat.
"""
import asyncio
import json
import logging
from collections import deque
from datetime import timezone
from typing import Optional

from fastapi import WebSocket, WebSocketDisconnect

from app.database import SessionLocal
from app.models import Ball, ChatCounter, Match
from app.schemas import BallResponse, ChatResponse
from app.services.chat import recent_messages

logger = logging.getLogger(__name__)

POLL_SECONDS = 0.2        # how soon balls from another process are noticed
REPLAY_PAGE = 500         # balls read from the database at a time
QUEUE_SIZE = 100          # live balls, and chats, held for a slow watcher
CHAT_REPLAY_LIMIT = 200   # chat is only caught up this far
SEND_TIMEOUT_SECONDS = 10

CLOSE_BAD_REQUEST = 4400
CLOSE_NOT_FOUND = 4404
CLOSE_MATCH_RESET = 4409

Message = tuple[int, str]


def ball_message(ball: Ball) -> Message:
    created_at = ball.created_at
    if created_at and created_at.tzinfo is None:  # SQLite does not store the time zone
        created_at = created_at.replace(tzinfo=timezone.utc)
    return ball.seq, json.dumps({
        "type": "ball",
        **BallResponse.model_validate(ball).model_dump(),
        "created_at": created_at.isoformat() if created_at else None,
    })


def read_newest(match_id: str) -> Optional[tuple[int, int]]:
    """The newest ball and chat numbers, or None if there is no such match."""
    with SessionLocal() as db:
        row = db.query(Match.last_seq, ChatCounter.last_seq).outerjoin(
            ChatCounter, ChatCounter.match_id == Match.id
        ).filter(Match.id == match_id).one_or_none()
        return None if row is None else (row[0], row[1] or 0)


def read_balls(match_id: str, after: int) -> list[Message]:
    with SessionLocal() as db:
        balls = db.query(Ball).filter(
            Ball.match_id == match_id, Ball.seq > after
        ).order_by(Ball.seq).limit(REPLAY_PAGE).all()
        return [ball_message(ball) for ball in balls]


def read_chat(match_id: str, after: int) -> list[Message]:
    with SessionLocal() as db:
        return [
            (message["chat_seq"], json.dumps({
                "type": "chat",
                **ChatResponse(**message).model_dump(mode="json"),
            }))
            for message in recent_messages(
                db, match_id, CHAT_REPLAY_LIMIT, after)
        ]


class Watcher:
    """Live messages waiting to be sent to one connection.

    If it falls behind, the oldest are dropped so that others are not held
    up. The gap in the numbers then shows that they must be read again.
    """

    def __init__(self):
        self.balls: deque[Message] = deque(maxlen=QUEUE_SIZE)
        self.chat: deque[Message] = deque(maxlen=QUEUE_SIZE)
        self.match_reset = False
        self.ready = asyncio.Event()


class MatchFeed:
    """New balls and chat of one match, for the watchers on this process."""

    def __init__(self, match_id: str, last_seq: int, last_chat_seq: int):
        self.match_id = match_id
        self.last_seq = last_seq
        self.last_chat_seq = last_chat_seq
        self.watchers: set[Watcher] = set()
        self.wake = asyncio.Event()
        self.task = asyncio.create_task(self._run())

    async def _run(self) -> None:
        while True:
            try:
                await asyncio.wait_for(self.wake.wait(), POLL_SECONDS)
            except asyncio.TimeoutError:
                pass
            self.wake.clear()

            try:
                newest = await asyncio.to_thread(read_newest, self.match_id)
                if newest is None or (
                    newest[0] < self.last_seq
                    or newest[1] < self.last_chat_seq
                ):
                    # Deleted, or deleted and created again.
                    for watcher in self.watchers:
                        watcher.match_reset = True
                        watcher.ready.set()
                    return
                await self._read_balls(newest[0])
            except Exception:
                # Nothing is lost: last_seq only moves after a good read.
                logger.exception("Live feed for %s failed", self.match_id)
                await asyncio.sleep(1)
                continue

            try:
                await self._read_chat(newest[1])
            except Exception:
                # Kept apart, so a chat problem cannot stop the balls.
                logger.exception("Live chat for %s failed", self.match_id)

    async def _read_balls(self, newest: int) -> None:
        while self.last_seq < newest:
            messages = await asyncio.to_thread(
                read_balls, self.match_id, self.last_seq)
            if not messages:
                return
            for watcher in self.watchers:
                watcher.balls.extend(messages)
                watcher.ready.set()
            self.last_seq = messages[-1][0]

    async def _read_chat(self, newest: int) -> None:
        if self.last_chat_seq >= newest:
            return
        messages = await asyncio.to_thread(
            read_chat, self.match_id, self.last_chat_seq)
        if messages:
            for watcher in self.watchers:
                watcher.chat.extend(messages)
                watcher.ready.set()
            self.last_chat_seq = messages[-1][0]


class LiveHub:
    def __init__(self):
        self._feeds: dict[str, MatchFeed] = {}
        self._loop: Optional[asyncio.AbstractEventLoop] = None

    def notify(self, match_id: str) -> None:
        """Say that a ball was saved. Safe to call from any thread.

        This only saves waiting for the next poll, so losing it is harmless.
        """
        loop = self._loop
        if loop is not None and not loop.is_closed():
            loop.call_soon_threadsafe(self._wake, match_id)

    def _wake(self, match_id: str) -> None:
        feed = self._feeds.get(match_id)
        if feed is not None:
            feed.wake.set()

    async def serve(self, websocket: WebSocket) -> None:
        self._loop = asyncio.get_running_loop()
        await websocket.accept()

        match_id = websocket.query_params.get("matchId", "")
        since = websocket.query_params.get("since")
        chat_since = websocket.query_params.get("chatSince")
        if not match_id or not all(
            value is None or (
                value.isascii() and value.isdigit() and len(value) <= 18
            ) for value in (since, chat_since)
        ):
            await websocket.close(
                CLOSE_BAD_REQUEST, "matchId and a whole number since are needed")
            return

        newest = await asyncio.to_thread(read_newest, match_id)
        if newest is None:
            await websocket.close(CLOSE_NOT_FOUND, "Match not found")
            return

        # Without `since`, start from now. A number from the future (for
        # example, from before a match was reset) also means start from now.
        cursor, chat_cursor = (
            last if value is None else min(int(value), last)
            for value, last in zip((since, chat_since), newest)
        )

        # Join the live feed before reading missed balls. A ball saved in
        # between then arrives twice, which is easy to skip, and never zero
        # times, which would be impossible to notice.
        feed, watcher = self._join(match_id, *newest)
        sender = asyncio.create_task(
            self._send(websocket, match_id, cursor, chat_cursor, watcher))
        listener = asyncio.create_task(self._wait_for_disconnect(websocket))
        try:
            await asyncio.wait(
                {sender, listener}, return_when=asyncio.FIRST_COMPLETED)
        finally:
            # Leave before waiting for anything: this connection may itself
            # be cancelled, and a forgotten watcher would never be freed.
            self._leave(feed, watcher)
            sender.cancel()
            listener.cancel()
            await asyncio.wait({sender, listener})
        for task in (sender, listener):
            error = None if task.cancelled() else task.exception()
            if error is not None and not isinstance(
                # A dropped connection, or one too slow to keep.
                error, (WebSocketDisconnect, RuntimeError, OSError,
                        asyncio.TimeoutError)
            ):
                logger.error("Live connection failed", exc_info=error)

    def _join(
        self, match_id: str, last_seq: int, last_chat_seq: int
    ) -> tuple[MatchFeed, Watcher]:
        feed = self._feeds.get(match_id)
        if feed is None or feed.task.done():
            feed = self._feeds[match_id] = MatchFeed(
                match_id, last_seq, last_chat_seq)
        watcher = Watcher()
        feed.watchers.add(watcher)
        return feed, watcher

    def _leave(self, feed: MatchFeed, watcher: Watcher) -> None:
        feed.watchers.discard(watcher)
        if not feed.watchers:
            feed.task.cancel()
            if self._feeds.get(feed.match_id) is feed:
                del self._feeds[feed.match_id]

    async def _send(
        self, websocket: WebSocket, match_id: str, cursor: int,
        chat_cursor: int, watcher: Watcher
    ) -> None:
        async def send(message: Message) -> int:
            await asyncio.wait_for(
                websocket.send_text(message[1]), SEND_TIMEOUT_SECONDS)
            return message[0]

        async def replay_balls() -> None:
            nonlocal cursor
            while messages := await asyncio.to_thread(
                read_balls, match_id, cursor
            ):
                for message in messages:
                    cursor = await send(message)
                if len(messages) < REPLAY_PAGE:
                    break

        async def send_waiting_balls() -> None:
            nonlocal cursor
            while watcher.balls:
                message = watcher.balls.popleft()
                if message[0] > cursor + 1:
                    await replay_balls()
                if message[0] > cursor:
                    cursor = await send(message)

        async def replay_chat() -> None:
            nonlocal chat_cursor
            for message in await asyncio.to_thread(
                read_chat, match_id, chat_cursor
            ):
                await send_waiting_balls()
                chat_cursor = await send(message)

        await replay_balls()
        await replay_chat()
        while True:
            await watcher.ready.wait()
            watcher.ready.clear()
            await send_waiting_balls()
            if watcher.match_reset:
                await websocket.close(
                    CLOSE_MATCH_RESET, "This match was deleted or reset")
                return
            while watcher.chat:
                message = watcher.chat.popleft()
                if message[0] > chat_cursor + 1:
                    await replay_chat()
                await send_waiting_balls()
                if message[0] > chat_cursor:
                    chat_cursor = await send(message)

    async def _wait_for_disconnect(self, websocket: WebSocket) -> None:
        while (await websocket.receive())["type"] != "websocket.disconnect":
            pass


hub = LiveHub()
