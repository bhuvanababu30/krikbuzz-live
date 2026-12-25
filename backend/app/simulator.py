"""Scores matches automatically: the endless demo, and ones admins start.

Every server process runs a Simulator, but each match is scored by only one
of them. A row in `simulations` records which process owns the match and
until when (its lease). `play_one_ball` checks the lease and extends it in
the same transaction that saves the ball, so a process that has lost its
lease cannot score. If a process dies, its lease runs out and another
process carries on from the saved balls.
"""
import asyncio
import logging
import random
import time
import uuid
from typing import Optional

from fastapi import HTTPException
from sqlalchemy import update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import settings
from app.database import SessionLocal
from app.models import Match, MatchPlayer, Simulation
from app.schemas import SimulateRequest
from app.services.ball_generator import (
    DEMO_TEAMS, default_lineup, next_ball
)
from app.services.player_rules import is_free_hit, read_innings
from app.services.retention import delete_old_demo_games
from app.services.scoring import (
    DEMO_MATCH_ID, add_ball, advance_cycle, get_lineup, innings_balls,
    lock_match
)
from app.websocket_manager import hub

logger = logging.getLogger(__name__)

CHECK_SECONDS = 0.25       # how often to look for matches needing a scorer
LEASE_MARGIN_MS = 700      # how late a ball may be before another takes over
RETRY_SECONDS = 0.3
MAX_FAILURES = 5
CLEANUP_SECONDS = 600      # how often old demo games are deleted


class LeaseLost(Exception):
    """Another process now scores this match, or it was stopped."""


def now_ms() -> int:
    return int(time.time() * 1000)


def _lease_end(simulation: Simulation) -> int:
    return now_ms() + max(simulation.interval_ms, 2000) + LEASE_MARGIN_MS


def _add_players(db: Session, match: Match, demo: bool) -> None:
    for team, name in ((1, match.team1), (2, match.team2)):
        for player in default_lineup(team, None if demo else name):
            db.add(MatchPlayer(match_id=match.id, **player))


def ensure_demo() -> None:
    """Make sure the demo match, its players and its simulation exist."""
    interval_ms = int(settings.demo_interval_seconds * 1000)
    with SessionLocal() as db:
        simulation = db.get(Simulation, DEMO_MATCH_ID)
        if simulation is not None:
            if simulation.interval_ms != interval_ms:
                simulation.interval_ms = interval_ms
                db.commit()
            return
        try:
            match = db.get(Match, DEMO_MATCH_ID)
            if match is None:
                match = Match(
                    id=DEMO_MATCH_ID, team1=DEMO_TEAMS[0], team2=DEMO_TEAMS[1],
                    status="live", overs_limit=settings.demo_overs)
                db.add(match)
                db.flush()
            else:
                match = lock_match(db, DEMO_MATCH_ID)

            if not get_lineup(db, match.id, 1):
                if match.last_seq:
                    # Scored by hand with other players: keep those balls in
                    # their own cycle and start a fresh one.
                    advance_cycle(match)
                _add_players(db, match, demo=True)

            db.add(Simulation(
                match_id=match.id, status="running",
                interval_ms=interval_ms))
            db.commit()
        except IntegrityError:
            db.rollback()  # another process created it first


def start_simulation(
    db: Session, match_id: str, request: SimulateRequest
) -> tuple[Simulation, bool]:
    """Ask for a match to be simulated. Returns (simulation, already_running).

    This only records the request. One of the server processes picks it up.
    """
    try:
        match = lock_match(db, match_id)
        simulation = db.get(Simulation, match_id, populate_existing=True)

        if simulation is not None and simulation.status == "running":
            if match_id != DEMO_MATCH_ID:
                raise HTTPException(
                    409, "A simulation is already running for this match")
            db.rollback()
            return db.get(Simulation, match_id), True

        if match_id == DEMO_MATCH_ID:
            raise HTTPException(
                503, "The demo match is starting. Try again in a moment.")
        if match.status == "completed":
            raise HTTPException(400, "This match is already completed")

        if not get_lineup(db, match_id, 1):
            if match.last_seq:
                raise HTTPException(
                    409, "This match was started without line-ups, so it "
                         "cannot be simulated")
            _add_players(db, match, demo=False)

        if simulation is None:
            simulation = Simulation(match_id=match_id)
            db.add(simulation)
        simulation.status = "running"
        simulation.interval_ms = int(request.interval_seconds * 1000)
        simulation.balls_left = request.balls
        simulation.owner = None
        simulation.lease_until_ms = 0
        simulation.error = None
        db.commit()
    except Exception:
        db.rollback()
        raise
    db.refresh(simulation)
    return simulation, False


def stop_simulation(db: Session, match_id: str) -> Simulation:
    try:
        lock_match(db, match_id)
        simulation = db.get(Simulation, match_id, populate_existing=True)
        if simulation is None or simulation.status != "running":
            raise HTTPException(409, "No simulation is running for this match")
        if match_id == DEMO_MATCH_ID:
            raise HTTPException(400, "The demo match always runs")
        simulation.status = "finished"
        simulation.owner = None
        db.commit()
    except Exception:
        db.rollback()
        raise
    db.refresh(simulation)
    return simulation


def claim_matches(owner: str) -> list[str]:
    """Take over every running simulation that nobody is scoring."""
    claimed = []
    with SessionLocal() as db:
        waiting = [row.match_id for row in db.query(Simulation.match_id).filter(
            Simulation.status == "running",
            Simulation.lease_until_ms < now_ms())]
        db.rollback()
        for match_id in waiting:
            # The database lets only one process make this change.
            result = db.execute(
                update(Simulation)
                .where(Simulation.match_id == match_id,
                       Simulation.status == "running",
                       Simulation.lease_until_ms < now_ms())
                .values(owner=owner,
                        lease_until_ms=now_ms() + 2000 + LEASE_MARGIN_MS)
                .execution_options(synchronize_session=False))
            db.commit()
            if result.rowcount == 1:
                claimed.append(match_id)
    return claimed


def _owned(db: Session, match_id: str, owner: str) -> Simulation:
    simulation = db.get(Simulation, match_id, populate_existing=True)
    if (
        simulation is None or simulation.status != "running"
        or simulation.owner != owner
    ):
        raise LeaseLost(match_id)
    return simulation


def play_one_ball(
    match_id: str, owner: str, rng: random.Random
) -> Optional[float]:
    """Score one ball. Returns seconds until the next, or None if finished."""
    with SessionLocal() as db:
        match = lock_match(db, match_id)
        simulation = _owned(db, match_id, owner)

        if match.status == "completed":
            if match_id != DEMO_MATCH_ID:
                simulation.status, simulation.owner = "finished", None
                db.commit()
                return None
            advance_cycle(match)

        innings = match.current_innings
        history = innings_balls(db, match_id, match.cycle, innings)
        add_ball(db, match, next_ball(
            innings=innings,
            state=read_innings(history),
            free_hit=is_free_hit(history[-1] if history else None),
            batting=[p.name for p in get_lineup(db, match_id, innings)],
            bowling=[(p.name, p.is_bowler)
                     for p in get_lineup(db, match_id, 3 - innings)],
            overs_limit=match.overs_limit,
            rng=rng,
        ))

        if simulation.balls_left is not None:
            simulation.balls_left -= 1
        if match_id != DEMO_MATCH_ID and (
            simulation.balls_left == 0 or match.status == "completed"
        ):
            simulation.status, simulation.owner = "finished", None
        else:
            simulation.lease_until_ms = _lease_end(simulation)

        interval = simulation.interval_ms / 1000
        running = simulation.status == "running"
        db.commit()
        return interval if running else None


def give_up(match_id: str, owner: str, error: Exception) -> None:
    """Called when a match keeps failing, so it is not retried for ever."""
    with SessionLocal() as db:
        match = lock_match(db, match_id)
        simulation = _owned(db, match_id, owner)
        if match_id == DEMO_MATCH_ID:
            # The demo must go on: leave this cycle and start a new one.
            advance_cycle(match)
        else:
            reason = getattr(error, "detail", None) or type(error).__name__
            simulation.status, simulation.owner = "failed", None
            simulation.error = str(reason)[:300]
        db.commit()


def release(owner: str) -> None:
    """Let another process take over at once when this one shuts down."""
    with SessionLocal() as db:
        db.execute(
            update(Simulation).where(Simulation.owner == owner)
            .values(owner=None, lease_until_ms=0)
            .execution_options(synchronize_session=False))
        db.commit()


class Simulator:
    def __init__(self):
        self.owner = uuid.uuid4().hex
        self.rng = random.Random()
        self._supervisor: Optional[asyncio.Task] = None
        self._cleaner: Optional[asyncio.Task] = None
        self._matches: dict[str, asyncio.Task] = {}

    def start(self) -> None:
        self._supervisor = asyncio.create_task(self._supervise())
        self._cleaner = asyncio.create_task(self._clean_up())

    async def stop(self) -> None:
        if self._supervisor is None:
            return
        tasks = [self._supervisor, self._cleaner, *self._matches.values()]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        self._supervisor = None
        try:
            await asyncio.to_thread(release, self.owner)
        except Exception:
            logger.exception("Could not release the simulator lease")

    async def _supervise(self) -> None:
        """Never lets an error out, so the API server is not affected."""
        while True:
            try:
                await asyncio.to_thread(ensure_demo)
                for match_id in await asyncio.to_thread(
                    claim_matches, self.owner
                ):
                    old = self._matches.get(match_id)
                    if old is None or old.done():
                        self._matches[match_id] = asyncio.create_task(
                            self._score(match_id))
            except Exception:
                logger.exception("Simulator check failed; trying again")
                await asyncio.sleep(1)
            await asyncio.sleep(CHECK_SECONDS)

    async def _clean_up(self) -> None:
        """Kept apart, so that a problem here cannot stop the scoring."""
        while True:
            await asyncio.sleep(CLEANUP_SECONDS)
            try:
                await asyncio.to_thread(
                    delete_old_demo_games, settings.demo_keep_games)
            except Exception:
                logger.exception("Demo cleanup failed; trying again later")

    async def _score(self, match_id: str) -> None:
        loop = asyncio.get_running_loop()
        due = loop.time()
        failures = 0
        while True:
            try:
                interval = await asyncio.to_thread(
                    play_one_ball, match_id, self.owner, self.rng)
            except LeaseLost:
                return
            except Exception as error:
                failures += 1
                logger.exception("Simulating %s failed (%d of %d)",
                                 match_id, failures, MAX_FAILURES)
                if failures >= MAX_FAILURES:
                    failures = 0
                    try:
                        await asyncio.to_thread(
                            give_up, match_id, self.owner, error)
                    except LeaseLost:
                        return
                    except Exception:
                        logger.exception("Could not stop %s", match_id)
                await asyncio.sleep(RETRY_SECONDS)
                continue

            failures = 0
            hub.notify(match_id)
            if interval is None:
                return
            # Count from when the ball was due, so delays do not add up.
            due = max(due + interval, loop.time())
            await asyncio.sleep(due - loop.time())


simulator = Simulator()
