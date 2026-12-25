from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.concurrency import run_in_threadpool
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.auth import get_current_fan, get_current_user
from app.database import get_db
from app.models import Match, User
from app.schemas import ChatCreate, ChatHistory, ChatResponse
from app.services.chat import recent_messages, save_message, use_rate_limit
from app.services.moderation import moderator
from app.websocket_manager import hub

router = APIRouter(prefix="/api/matches", tags=["Fan Chat"])


# POST A MESSAGE (FANS ONLY)
@router.post(
    "/{match_id}/chat", response_model=ChatResponse, status_code=201
)
async def post_message(
    match_id: str,
    data: ChatCreate,
    db: Session = Depends(get_db),
    current_fan: User = Depends(get_current_fan)
):
    fan_id = current_fan.id
    # Moderation can take seconds. Give the database connection back first,
    # and wait without using a thread, so scoring is never held up.
    await run_in_threadpool(db.close)

    try:
        await run_in_threadpool(use_rate_limit, match_id, fan_id)
        if not await moderator.allows(data.text):
            raise HTTPException(
                422, "Your message was blocked because it looks abusive")
        message = await run_in_threadpool(
            save_message, match_id, fan_id, data.text)
    except OperationalError:
        raise HTTPException(
            503, "The message was not saved. Please try again.",
            headers={"Retry-After": "1"})

    hub.notify(match_id)
    return message


# GET THE LATEST MESSAGES (AUTHENTICATED USERS)
@router.get("/{match_id}/chat", response_model=ChatHistory)
def get_messages(
    match_id: str,
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    if db.get(Match, match_id) is None:
        raise HTTPException(404, "Match not found")
    return {"messages": recent_messages(db, match_id, limit)}
