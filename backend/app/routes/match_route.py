from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import (
    Ball, ChatCounter, ChatMessage, CommentaryJob, Match, MatchPlayer,
    Prediction, Simulation, User
)
from app.schemas import (
    MatchCreate, MatchUpdate, MatchResponse, MatchSummaryResponse
)
from app.auth import get_current_user, get_current_admin
from app.services.scoring import (
    complete_innings as finish_innings, lock_match, require_manual_control,
    resolve_stored_cycle, summarise_match
)


router = APIRouter(
    prefix="/api/matches",
    tags=["Matches"]
)


# CREATE A NEW MATCH (ADMIN ONLY)
# The address with a trailing slash still works for older clients.
@router.post("/", include_in_schema=False, status_code=201,
             response_model=MatchResponse)
@router.post(
    "",
    response_model=MatchResponse,
    status_code=status.HTTP_201_CREATED
)
def create_match(
    data: MatchCreate,
    db: Session = Depends(get_db),
    current_admin: User = Depends(get_current_admin)
):
    if data.team1.lower() == data.team2.lower():
        raise HTTPException(
            status_code=400,
            detail="Both teams cannot be the same"
        )

    existing_match = db.query(Match).filter(
        Match.id == data.id
    ).first()

    if existing_match:
        raise HTTPException(
            status_code=409,
            detail="Match ID already exists"
        )

    match = Match(
        id=data.id,
        team1=data.team1,
        team2=data.team2,
        status=data.status,
        current_innings=data.current_innings,
        overs_limit=data.overs_limit
    )

    db.add(match)
    try:
        db.commit()
    except IntegrityError:
        # Someone created the same match a moment earlier.
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Match ID already exists"
        )
    db.refresh(match)

    return match


# GET ALL MATCHES (AUTHENTICATED USERS)
@router.get("/", include_in_schema=False,
            response_model=list[MatchResponse])
@router.get("", response_model=list[MatchResponse])
def get_all_matches(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    return db.query(Match).order_by(
        Match.created_at.desc()
    ).all()


# GET MATCH BY ID (AUTHENTICATED USERS)
@router.get("/{match_id}", response_model=MatchResponse)
def get_match(
    match_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    match = db.query(Match).filter(
        Match.id == match_id
    ).first()

    if not match:
        raise HTTPException(
            status_code=404,
            detail="Match not found"
        )

    return match


# GET INNINGS TOTALS, TARGET AND RESULT (AUTHENTICATED USERS)
@router.get("/{match_id}/summary", response_model=MatchSummaryResponse)
def get_match_summary(
    match_id: str,
    cycle: Optional[int] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    match = db.query(Match).filter(
        Match.id == match_id
    ).first()

    if not match:
        raise HTTPException(status_code=404, detail="Match not found")

    return summarise_match(
        db, match, resolve_stored_cycle(db, match, cycle))


# UPDATE MATCH (ADMIN ONLY)
@router.put("/{match_id}", response_model=MatchResponse)
def update_match(
    match_id: str,
    data: MatchUpdate,
    db: Session = Depends(get_db),
    current_admin: User = Depends(get_current_admin)
):
    match = lock_match(db, match_id)
    require_manual_control(db, match_id)

    update_data = data.model_dump(exclude_unset=True)

    # Changing the limit later would rewrite results already decided.
    if (
        update_data.get("overs_limit", match.overs_limit) != match.overs_limit
        and match.last_seq > 0
    ):
        raise HTTPException(
            status_code=400,
            detail="The overs limit cannot change after the first ball"
        )

    for field, value in update_data.items():
        setattr(match, field, value)

    if match.team1.lower() == match.team2.lower():
        raise HTTPException(
            status_code=400,
            detail="Both teams cannot be the same"
        )

    db.commit()
    db.refresh(match)

    return match


# COMPLETE CURRENT INNINGS (ADMIN ONLY)
@router.post("/{match_id}/complete-innings")
def complete_innings(
    match_id: str,
    db: Session = Depends(get_db),
    current_admin: User = Depends(get_current_admin)
):
    match = finish_innings(db, match_id)

    if match.status == "completed":
        message = "Second innings completed. Match finished."
    else:
        message = "First innings completed. Second innings started."

    return {
        "message": message,
        "match_id": match_id,
        "current_innings": match.current_innings,
        "status": match.status
    }


# DELETE MATCH (ADMIN ONLY)
# A match with history is only deleted when the admin adds ?force=true.
@router.delete("/{match_id}")
def delete_match(
    match_id: str,
    force: bool = False,
    db: Session = Depends(get_db),
    current_admin: User = Depends(get_current_admin)
):
    match = lock_match(db, match_id)
    require_manual_control(db, match_id)

    history = [
        db.query(model).filter(model.match_id == match_id)
        for model in (Ball, Prediction, ChatMessage)
    ]

    if not force and any(query.first() for query in history):
        raise HTTPException(
            status_code=409,
            detail=(
                "This match has balls, predictions or chat messages. "
                "Add ?force=true to delete them as well."
            )
        )

    # Jobs refer to balls, so they go first.
    db.query(CommentaryJob).filter(
        CommentaryJob.match_id == match_id
    ).delete(synchronize_session=False)
    for query in history:
        query.delete(synchronize_session=False)
    for model in (MatchPlayer, Simulation, ChatCounter):
        db.query(model).filter(model.match_id == match_id).delete(
            synchronize_session=False
        )

    db.delete(match)
    db.commit()

    return {
        "message": "Match deleted successfully",
        "match_id": match_id
    }
