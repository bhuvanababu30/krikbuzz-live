from fastapi import APIRouter, Depends, HTTPException
from fastapi.concurrency import run_in_threadpool
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.database import get_db
from app.models import QuestionAttempt, User
from app.schemas import AskRequest, AskResponse
from app.services.ask import answer_question
from app.services.chat import use_rate_limit

router = APIRouter(prefix="/api/matches", tags=["Ask the Match"])

# Each question may cost an AI request.
MAX_QUESTIONS = 20
QUESTION_WINDOW_MS = 60_000


# ASK A QUESTION ABOUT A MATCH (AUTHENTICATED USERS)
@router.post("/{match_id}/ask", response_model=AskResponse)
async def ask_the_match(
    match_id: str,
    data: AskRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    user_id = current_user.id
    # The AI can take seconds, so give the database connection back first.
    await run_in_threadpool(db.close)

    try:
        await run_in_threadpool(
            use_rate_limit, match_id, user_id, QuestionAttempt, MAX_QUESTIONS,
            QUESTION_WINDOW_MS, "You can ask 20 questions every minute")
        answer = await answer_question(match_id, data.question, data.cycle)
    except OperationalError:
        raise HTTPException(
            503, "The match data could not be read. Please try again.",
            headers={"Retry-After": "1"})
    return {"answer": answer}
