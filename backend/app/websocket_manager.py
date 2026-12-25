"""Sends every ball to everyone watching, in order, without gaps.

The database is the only source of truth. Each server process has one
MatchFeed per watched match, which reads newly saved balls and hands them to
its watchers. Because it reads the database, it also sees balls saved by
another server process.

A watcher's messages come from two places: the database (balls missed before
connecting) and the live feed. `_send_balls` joins them using sequence
numbers, which have no gaps within a match:
  - already sent         -> skip it, so nothing is repeated
  - next number          -> send it
  - a number was skipped -> read the missing balls from the database first
"""
import asyncio
import json
import logging
from datetime import timezone
from typing import Optional

from fastapi import WebSocket, WebSocketDisconnect

from app.database import SessionLocal
from app.models import Ball, Match
from app.schemas import BallResponse

logger = logging.getLogger(__name__)

POLL_SECONDS = 0.2        # how soon balls from another process are noticed
REPLAY_PAGE = 500         # balls read from the database at a time
QUEUE_SIZE = 100          # live balls held for a slow watcher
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


def read_last_seq(match_id: str) -> Optional[int]:
    """The newest sequence number, or None if there is no such match."""
    with SessionLocal() as db:
        return db.query(Match.last_seq).filter(Match.id == match_id).scalar()


def read_balls(match_id: str, after: int) -> list[Message]:
    with SessionLocal() as db:
        balls = db.query(Ball).filter(
            Ball.match_id == match_id, Ball.seq > after
        ).order_by(Ball.seq).limit(REPLAY_PAGE).all()
        return [ball_message(ball) for ball in balls]


class MatchFeed:
    """The live balls of one match, for the watchers on this process."""

    def __init__(self, match_id: str, last_seq: int):
        self.match_id = match_id
        self.last_seq = last_seq
        self.watchers: set[asyncio.Queue] = set()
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
                newest = await asyncio.to_thread(read_last_seq, self.match_id)
                if newest is None or newest < self.last_seq:
                    # Deleted, or deleted and created again.
                    self._publish(None)
                    return
                while self.last_seq < newest:
                    messages = await asyncio.to_thread(
                        read_balls, self.match_id, self.last_seq)
                    if not messages:
                        break
                    for message in messages:
                        self._publish(message)
                    self.last_seq = messages[-1][0]
            except Exception:
                # Nothing is lost: last_seq only moves after a good read.
                logger.exception("Live feed for %s failed", self.match_id)
                await asyncio.sleep(1)

    def _publish(self, message: Optional[Message]) -> None:
        for queue in self.watchers:
            if queue.full():
                # A slow watcher must not hold up the others. It will notice
                # the gap and read these balls from the database instead.
                while not queue.empty():
                    queue.get_nowait()
            queue.put_nowait(message)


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
        if not match_id or (since is not None and not (
            since.isascii() and since.isdigit() and len(since) <= 18
        )):
            await websocket.close(
                CLOSE_BAD_REQUEST, "matchId and a whole number since are needed")
            return

        last_seq = await asyncio.to_thread(read_last_seq, match_id)
        if last_seq is None:
            await websocket.close(CLOSE_NOT_FOUND, "Match not found")
            return

        # Without `since`, start from now. A number from the future (for
        # example, from before a match was reset) also means start from now.
        cursor = last_seq if since is None else min(int(since), last_seq)

        # Join the live feed before reading missed balls. A ball saved in
        # between then arrives twice, which is easy to skip, and never zero
        # times, which would be impossible to notice.
        feed, queue = self._join(match_id, last_seq)
        sender = asyncio.create_task(
            self._send_balls(websocket, match_id, cursor, queue))
        listener = asyncio.create_task(self._wait_for_disconnect(websocket))
        try:
            await asyncio.wait(
                {sender, listener}, return_when=asyncio.FIRST_COMPLETED)
        finally:
            # Leave before waiting for anything: this connection may itself
            # be cancelled, and a forgotten watcher would never be freed.
            self._leave(feed, queue)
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
        self, match_id: str, last_seq: int
    ) -> tuple[MatchFeed, asyncio.Queue]:
        feed = self._feeds.get(match_id)
        if feed is None or feed.task.done():
            feed = self._feeds[match_id] = MatchFeed(match_id, last_seq)
        queue: asyncio.Queue = asyncio.Queue(QUEUE_SIZE)
        feed.watchers.add(queue)
        return feed, queue

    def _leave(self, feed: MatchFeed, queue: asyncio.Queue) -> None:
        feed.watchers.discard(queue)
        if not feed.watchers:
            feed.task.cancel()
            if self._feeds.get(feed.match_id) is feed:
                del self._feeds[feed.match_id]

    async def _send_balls(
        self, websocket: WebSocket, match_id: str, cursor: int,
        queue: asyncio.Queue
    ) -> None:
        async def send(message: Message) -> int:
            await asyncio.wait_for(
                websocket.send_text(message[1]), SEND_TIMEOUT_SECONDS)
            return message[0]

        async def replay(after: int) -> int:
            while messages := await asyncio.to_thread(
                read_balls, match_id, after
            ):
                for message in messages:
                    after = await send(message)
                if len(messages) < REPLAY_PAGE:
                    break
            return after

        cursor = await replay(cursor)
        while True:
            message = await queue.get()
            if message is None:
                await websocket.close(
                    CLOSE_MATCH_RESET, "This match was deleted or reset")
                return
            if message[0] > cursor + 1:
                cursor = await replay(cursor)
            if message[0] > cursor:
                cursor = await send(message)

    async def _wait_for_disconnect(self, websocket: WebSocket) -> None:
        while (await websocket.receive())["type"] != "websocket.disconnect":
            pass


hub = LiveHub()
