"""Saving deliveries safely, even when several arrive at the same moment."""
from fastapi import HTTPException
from sqlalchemy import update
from sqlalchemy.orm import Session

from app.models import Ball, Match
from app.schemas import BallCreate


def record_ball(db: Session, match_id: str, data: BallCreate) -> Ball:
    """Store one delivery and give it the next sequence number.

    The first statement updates the match row, which makes the database lock
    it (SQLite locks the whole file). Any other delivery for this match waits
    here until we commit, so each one sees the balls saved before it. If a
    check fails, the rollback also undoes the counter and leaves no gap.
    """
    # End any earlier read so this transaction starts with the lock.
    db.rollback()

    try:
        seq = db.execute(
            update(Match)
            .where(Match.id == match_id)
            .values(last_seq=Match.last_seq + 1)
            .returning(Match.last_seq)
            .execution_options(synchronize_session=False)
        ).scalar_one_or_none()

        if seq is None:
            raise HTTPException(status_code=404, detail="Match not found")

        match = db.get(Match, match_id, populate_existing=True)

        if match.status == "completed":
            raise HTTPException(
                status_code=400,
                detail="Cannot add balls to a completed match"
            )

        if data.innings != match.current_innings:
            raise HTTPException(
                status_code=400,
                detail="This is not the current innings"
            )

        previous_legal_balls = (
            db.query(Ball)
            .filter(
                Ball.match_id == match_id,
                Ball.innings == data.innings,
                Ball.is_legal.is_(True)
            )
            .count()
        )

        penalty_runs = 1 if data.extra_type in ["wide", "no_ball"] else 0

        ball = Ball(
            match_id=match_id,
            seq=seq,
            innings=data.innings,
            over_number=previous_legal_balls // 6,
            ball_in_over=(previous_legal_balls % 6) + 1,
            batter=data.batter,
            bowler=data.bowler,
            runs_batter=data.runs_batter,
            extras=data.extras,
            extra_type=data.extra_type,
            total_runs=data.runs_batter + data.extras + penalty_runs,
            is_legal=data.extra_type not in ["wide", "no_ball"],
            is_wicket=data.is_wicket,
            dismissal=data.dismissal,
            commentary=data.commentary
        )

        db.add(ball)
        db.commit()
    except Exception:
        db.rollback()
        raise

    db.refresh(ball)
    return ball
