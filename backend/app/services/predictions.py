"""Saving predictions and ranking fans.

Overs are numbered from 1 here, as fans see them. Balls store `over_number`
from 0, so prediction over 1 is over_number 0. Points are awarded in
app/services/scoring.py, together with the ball that finishes the over.
"""
from fastapi import HTTPException
from sqlalchemy import case, func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import Ball, Match, Prediction, User
from app.schemas import PredictionCreate
from app.services.prediction_rules import EXACT_POINTS
from app.services.scoring import lock_match


def overs_started(db: Session, match: Match) -> int:
    """How many overs of the current innings have had a delivery.

    A wide or no-ball counts: it is the first ball bowled in the over.
    """
    newest = db.query(func.max(Ball.over_number)).filter(
        Ball.match_id == match.id,
        Ball.cycle == match.cycle,
        Ball.innings == match.current_innings
    ).scalar()
    return 0 if newest is None else newest + 1


def save_prediction(
    db: Session, match_id: str, user_id: int, data: PredictionCreate
) -> Prediction:
    """Save a prediction, unless its over has started.

    Balls take the same lock, so a ball cannot be bowled between the check
    and the save.
    """
    try:
        match = lock_match(db, match_id)

        if match.status == "completed":
            raise HTTPException(409, "This match is already completed")
        if data.innings < match.current_innings:
            raise HTTPException(409, "That innings is already over")
        if data.innings > match.current_innings:
            raise HTTPException(400, "That innings has not started yet")
        if data.over > match.overs_limit:
            raise HTTPException(
                400, f"This match has {match.overs_limit} overs per innings")
        if data.over <= overs_started(db, match):
            raise HTTPException(
                409, "Predictions are locked: that over has already started")

        prediction = Prediction(
            match_id=match_id,
            user_id=user_id,
            cycle=match.cycle,
            innings=data.innings,
            over=data.over,
            bucket=data.bucket,
        )
        db.add(prediction)
        db.commit()
    except IntegrityError:
        # The database allows one per fan, over, innings and cycle.
        db.rollback()
        raise HTTPException(409, "You have already predicted that over")
    except Exception:
        db.rollback()
        raise

    db.refresh(prediction)
    return prediction


def get_leaderboard(
    db: Session, match_id: str, cycle: int, limit: int
) -> list[dict]:
    """Fans who predicted in this cycle. Equal points share a rank: 1, 1, 3."""
    points = func.coalesce(func.sum(Prediction.points), 0)
    rows = db.query(
        func.rank().over(order_by=points.desc()).label("rank"),
        User.id.label("user_id"),
        User.name.label("name"),
        points.label("points"),
        func.count(Prediction.id).label("predictions"),
        func.count(case((Prediction.scored.is_(True), 1))).label("scored"),
        func.count(
            case((Prediction.points == EXACT_POINTS, 1))).label("exact"),
    ).join(User, User.id == Prediction.user_id).filter(
        Prediction.match_id == match_id,
        Prediction.cycle == cycle,
        User.role == "fan"
    ).group_by(User.id, User.name).order_by(
        points.desc(), User.name, User.id
    ).limit(limit)
    return [dict(row._mapping) for row in rows]
