"""Asks Claude for a better line about each ball, in the background.

Scoring only leaves a row in `commentary_jobs`, in the same transaction as
the ball, so it never waits for the AI. Every server process runs a
Commentator, but a job is claimed by only one of them, and is deleted in the
same transaction that saves its line. If a process dies, its claim runs out
and another process takes over.

Each ball is asked about once. If that fails, it keeps its basic line.
"""
import asyncio
import json
import logging
import time
import uuid
from typing import Optional

from sqlalchemy import delete, update

from app.config import settings
from app.database import SessionLocal
from app.models import Ball, CommentaryJob, Match
from app.services.ai import AIUnavailable, ai
from app.services.commentary import INSTRUCTIONS, ball_facts, find_problem
from app.services.scoring import DEMO_MATCH_ID
from app.websocket_manager import hub

logger = logging.getLogger(__name__)

CHECK_SECONDS = 0.3
MAX_PARALLEL = 4
# A line about an older ball is no longer worth paying for.
JOB_LIFE_MS = 60_000
# Fans may be connected to another process, so give it time to claim the job.
UNWATCHED_WAIT_MS = 2_000


def now_ms() -> int:
    return int(time.time() * 1000)


def claim_jobs(limit: int, demo_watched: bool) -> list[tuple[int, str]]:
    """Take up to `limit` waiting jobs, and drop those not worth doing."""
    now = now_ms()
    claim_ends = now + int(settings.ai_commentary_timeout_seconds * 1000) + 5000
    claimed = []
    with SessionLocal() as db:
        waiting = db.query(
            CommentaryJob.ball_id, CommentaryJob.match_id,
            CommentaryJob.created_ms
        ).filter(
            CommentaryJob.claimed_until_ms < now
        ).order_by(CommentaryJob.ball_id).all()
        db.rollback()

        for ball_id, match_id, created_ms in waiting:
            age = now - created_ms
            unwatched = match_id == DEMO_MATCH_ID and not demo_watched
            free = (CommentaryJob.ball_id == ball_id,
                    CommentaryJob.claimed_until_ms < now)
            if age > JOB_LIFE_MS or (unwatched and age > UNWATCHED_WAIT_MS):
                db.execute(delete(CommentaryJob).where(*free))
                db.commit()
            elif not unwatched and len(claimed) < limit:
                claim = uuid.uuid4().hex
                # The database lets only one process make this change.
                result = db.execute(
                    update(CommentaryJob).where(*free)
                    .values(claim=claim, claimed_until_ms=claim_ends)
                    .execution_options(synchronize_session=False))
                db.commit()
                if result.rowcount == 1:
                    claimed.append((ball_id, claim))
    return claimed


def read_facts(ball_id: int) -> Optional[tuple[Ball, dict]]:
    with SessionLocal() as db:
        ball = db.get(Ball, ball_id)
        return None if ball is None else (ball, ball_facts(db, ball))


def finish_job(
    ball: Ball, claim: str, line: Optional[str]
) -> bool:
    """Save the line, if there is one, and delete the job.

    Does nothing if the claim was lost or the match has been deleted.
    """
    with SessionLocal() as db:
        # Numbering the line locks the match, so lines become visible in
        # number order and the live feed cannot skip one.
        number = db.execute(
            update(Match).where(Match.id == ball.match_id)
            .values(last_commentary_seq=(
                Match.last_commentary_seq + (1 if line else 0)))
            .returning(Match.last_commentary_seq)
            .execution_options(synchronize_session=False)
        ).scalar_one_or_none()
        deleted = db.execute(delete(CommentaryJob).where(
            CommentaryJob.ball_id == ball.id, CommentaryJob.claim == claim))
        if number is None or deleted.rowcount != 1:
            db.rollback()
            return False
        if line:
            db.execute(
                update(Ball).where(Ball.id == ball.id)
                .values(commentary=line, commentary_source="ai",
                        commentary_seq=number)
                .execution_options(synchronize_session=False))
        db.commit()
        return bool(line)


class Commentator:
    def __init__(self):
        self._task: Optional[asyncio.Task] = None
        self._writing: set[asyncio.Task] = set()

    def start(self) -> None:
        if ai.configured:
            self._task = asyncio.create_task(self._run())

    async def stop(self) -> None:
        tasks = [task for task in (self._task, *self._writing) if task]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        self._task = None

    async def _run(self) -> None:
        """Never lets an error out, so the API server is not affected."""
        while True:
            try:
                room = MAX_PARALLEL - len(self._writing) if ai.available else 0
                demo_watched = (settings.ai_commentary_unwatched_demo
                                or hub.is_watched(DEMO_MATCH_ID))
                for job in await asyncio.to_thread(
                    claim_jobs, room, demo_watched
                ):
                    task = asyncio.create_task(self._write(*job))
                    self._writing.add(task)
                    task.add_done_callback(self._writing.discard)
            except Exception:
                logger.exception("Commentary check failed; trying again")
                await asyncio.sleep(1)
            await asyncio.sleep(CHECK_SECONDS)

    async def _write(self, ball_id: int, claim: str) -> None:
        try:
            found = await asyncio.to_thread(read_facts, ball_id)
            if found is None:
                return
            ball, facts = found
            line = None
            try:
                line = await ai.ask(
                    settings.ai_commentary_timeout_seconds, INSTRUCTIONS,
                    json.dumps(facts, ensure_ascii=False))
                if problem := find_problem(line, ball, facts):
                    logger.warning(
                        "AI commentary for %s ball %d was not used: it has "
                        "%s. Kept the basic line.",
                        ball.match_id, ball.seq, problem)
                    line = None
            except AIUnavailable as error:
                logger.warning(
                    "AI commentary for %s ball %d failed (%s). Kept the "
                    "basic line.", ball.match_id, ball.seq, error)
            if await asyncio.to_thread(finish_job, ball, claim, line):
                hub.notify(ball.match_id)
        except Exception:
            # The claim runs out, so the job is tried again or dropped.
            logger.exception("Could not write commentary")


commentator = Commentator()
