"""Deletes the balls of old demo games, so that the database stops growing.

The demo bowls about 43,000 balls a day and never ends. Only this is deleted:

  - balls of the match called `demo`,
  - from finished games older than the newest DEMO_KEEP_GAMES finished ones,
  - in games made entirely by the simulator.

A game with even one ball that a person may have entered is kept. Users,
predictions, points, chat and every other match are never touched.
"""
import logging

from sqlalchemy import and_, case, delete, func, select
from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.models import Ball, CommentaryJob, Match, MatchPlayer
from app.services.scoring import DEMO_MATCH_ID, lock_match

logger = logging.getLogger(__name__)


def old_demo_games(db: Session, keep: int) -> dict[int, int]:
    """The demo cycles that may be deleted, and how many balls each has."""
    match = db.get(Match, DEMO_MATCH_ID)
    if match is None or keep < 1:  # 0 means keep everything
        return {}
    players = select(MatchPlayer.name).where(
        MatchPlayer.match_id == DEMO_MATCH_ID)
    simulated = and_(
        # Lines typed by a scorer say "scorer", and unknown ones are empty.
        Ball.commentary_source.in_(("basic", "ai")),
        Ball.batter.in_(players), Ball.bowler.in_(players))
    rows = db.query(Ball.cycle, func.count(Ball.id)).filter(
        Ball.match_id == DEMO_MATCH_ID, Ball.cycle < match.cycle - keep
    ).group_by(Ball.cycle).having(
        func.sum(case((simulated, 0), else_=1)) == 0
    ).order_by(Ball.cycle)
    return {cycle: balls for cycle, balls in rows}


def delete_old_demo_games(keep: int) -> dict[int, int]:
    """Delete them, one short transaction each, so that scoring never waits."""
    with SessionLocal() as db:
        games = old_demo_games(db, keep)
        for cycle in games:
            # Several servers may do this at once. The lock makes them take
            # turns, and the later ones find nothing left to delete.
            lock_match(db, DEMO_MATCH_ID)
            in_game = (Ball.match_id == DEMO_MATCH_ID, Ball.cycle == cycle)
            db.execute(delete(CommentaryJob).where(
                CommentaryJob.ball_id.in_(select(Ball.id).where(*in_game))
            ).execution_options(synchronize_session=False))
            db.execute(delete(Ball).where(*in_game).execution_options(
                synchronize_session=False))
            db.commit()
    if games:
        logger.info("Deleted %d balls of %d old demo games",
                    sum(games.values()), len(games))
    return games
