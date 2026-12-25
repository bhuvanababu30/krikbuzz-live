from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.auth import get_current_fan, get_current_user
from app.database import get_db
from app.models import Match, Prediction, User
from app.schemas import (
    LeaderboardResponse, MyPredictions, PredictionCreate, PredictionResponse
)
from app.services.predictions import get_leaderboard, save_prediction
from app.services.scoring import resolve_cycle

router = APIRouter(prefix="/api/matches", tags=["Predictions"])


# PREDICT THE RUNS IN A FUTURE OVER (FANS ONLY)
@router.post(
    "/{match_id}/predictions",
    response_model=PredictionResponse,
    status_code=201
)
def predict(
    match_id: str,
    data: PredictionCreate,
    db: Session = Depends(get_db),
    current_fan: User = Depends(get_current_fan)
):
    try:
        return save_prediction(db, match_id, current_fan.id, data)
    except OperationalError:
        raise HTTPException(
            status_code=503,
            detail="The prediction was not saved. Please try again.",
            headers={"Retry-After": "1"}
        )


# GET MY OWN PREDICTIONS (AUTHENTICATED USERS)
@router.get("/{match_id}/predictions", response_model=MyPredictions)
def my_predictions(
    match_id: str,
    cycle: Optional[int] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    match = db.get(Match, match_id)
    if match is None:
        raise HTTPException(404, "Match not found")

    cycle = resolve_cycle(match, cycle)
    return {
        "match_id": match_id,
        "cycle": cycle,
        "predictions": db.query(Prediction).filter(
            Prediction.match_id == match_id,
            Prediction.cycle == cycle,
            Prediction.user_id == current_user.id
        ).order_by(Prediction.innings, Prediction.over).all(),
    }


# RANK FANS BY POINTS (AUTHENTICATED USERS)
@router.get("/{match_id}/leaderboard", response_model=LeaderboardResponse)
def leaderboard(
    match_id: str,
    cycle: Optional[int] = None,
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    match = db.get(Match, match_id)
    if match is None:
        raise HTTPException(404, "Match not found")

    cycle = resolve_cycle(match, cycle)
    return {
        "match_id": match_id,
        "cycle": cycle,
        "leaderboard": get_leaderboard(db, match_id, cycle, limit),
    }
