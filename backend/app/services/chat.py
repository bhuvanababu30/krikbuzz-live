"""Storing chat messages, and limiting how fast each fan can post."""
import time

from fastapi import HTTPException
from sqlalchemy import update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.models import ChatAttempt, ChatCounter, ChatMessage, Match, User

MAX_MESSAGES = 5
WINDOW_MS = 10_000


def now_ms() -> int:
    return int(time.time() * 1000)


def use_rate_limit(
    match_id: str, user_id: int, kind=ChatAttempt,
    limit: int = MAX_MESSAGES, window_ms: int = WINDOW_MS,
    refusal: str = "You can send 5 messages every 10 seconds"
) -> None:
    """Count one attempt to post, or refuse it with HTTP 429.

    Attempts are counted per fan across all matches, in the database, so
    reconnecting, logging in again or reaching another server makes no
    difference. Messages that moderation then rejects count too.
    """
    with SessionLocal() as db:
        # Lock this fan's row, so parallel requests are counted one by one.
        db.execute(
            update(User).where(User.id == user_id).values(role=User.role)
            .execution_options(synchronize_session=False))

        if db.get(Match, match_id) is None:
            raise HTTPException(404, "Match not found")

        now = now_ms()
        attempts = db.query(kind).filter(kind.user_id == user_id)
        attempts.filter(kind.at_ms <= now - window_ms).delete(
            synchronize_session=False)

        recent = [row.at_ms for row in attempts.order_by(kind.at_ms)]
        if len(recent) >= limit:
            wait_ms = recent[-limit] + window_ms - now
            raise HTTPException(
                429, refusal,
                headers={"Retry-After": str(max(-(-wait_ms // 1000), 1))})

        db.add(kind(user_id=user_id, at_ms=now))
        db.commit()


def save_message(match_id: str, user_id: int, text: str) -> dict:
    """Store an approved message with the next number for its match."""
    for _ in range(5):
        with SessionLocal() as db:
            try:
                message = ChatMessage(
                    match_id=match_id, user_id=user_id, text=text,
                    seq=_next_seq(db, match_id))
                db.add(message)
                db.commit()
            except IntegrityError:
                # Two first messages at once, or the match was just deleted.
                continue
            return describe(message, db.get(User, user_id).name)
    raise HTTPException(503, "The message was not saved. Please try again.")


def _next_seq(db: Session, match_id: str) -> int:
    # Updating the counter locks it until we commit, so messages become
    # visible in number order and the live feed cannot skip one.
    seq = db.execute(
        update(ChatCounter)
        .where(ChatCounter.match_id == match_id)
        .values(last_seq=ChatCounter.last_seq + 1)
        .returning(ChatCounter.last_seq)
        .execution_options(synchronize_session=False)
    ).scalar_one_or_none()
    if seq is None:
        if db.get(Match, match_id) is None:
            raise HTTPException(404, "Match not found")
        seq = 1
        db.add(ChatCounter(match_id=match_id, last_seq=seq))
        db.flush()
    return seq


def describe(message: ChatMessage, user_name: str) -> dict:
    # Called chat_seq, not seq, so it is never mistaken for a ball's number.
    return {
        "chat_seq": message.seq,
        "match_id": message.match_id,
        "user_id": message.user_id,
        "user_name": user_name,
        "text": message.text,
        "created_at": message.created_at,
    }


def recent_messages(
    db: Session, match_id: str, limit: int, after: int = 0
) -> list[dict]:
    """The newest messages after a number, oldest first."""
    rows = db.query(ChatMessage, User.name).join(
        User, User.id == ChatMessage.user_id
    ).filter(
        ChatMessage.match_id == match_id, ChatMessage.seq > after
    ).order_by(ChatMessage.seq.desc()).limit(limit).all()
    return [describe(message, name) for message, name in reversed(rows)]
