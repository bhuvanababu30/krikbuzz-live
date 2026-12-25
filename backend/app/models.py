from sqlalchemy import (
    BigInteger, Column, Integer, String, Boolean, DateTime,
    ForeignKey, Index, UniqueConstraint, Text, false
)
from datetime import datetime, timezone

from app.database import Base


def utc_now():
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(100), nullable=False)
    email = Column(String(255), unique=True, index=True, nullable=False)
    hashed_password = Column(String(255), nullable=False)
    role = Column(String(20), default="fan", nullable=False)
    created_at = Column(DateTime(timezone=True), default=utc_now)


class Match(Base):
    __tablename__ = "matches"

    id = Column(String(50), primary_key=True)
    team1 = Column(String(100), nullable=False)
    team2 = Column(String(100), nullable=False)
    status = Column(String(30), default="live")
    current_innings = Column(Integer, default=1)

    overs_limit = Column(
        Integer, default=20, server_default="20", nullable=False
    )

    # Goes up each time the demo match is replayed. Other matches stay on 1.
    cycle = Column(Integer, default=1, server_default="1", nullable=False)

    # Sequence number of the newest ball. See app/services/scoring.py.
    last_seq = Column(Integer, default=0, server_default="0", nullable=False)

    # Counts the AI lines of this match, in the order they were saved.
    last_commentary_seq = Column(
        Integer, default=0, server_default="0", nullable=False
    )

    created_at = Column(DateTime(timezone=True), default=utc_now)


class Ball(Base):
    __tablename__ = "balls"

    id = Column(Integer, primary_key=True, index=True)
    match_id = Column(String(50), ForeignKey("matches.id"), nullable=False)
    # Keeps increasing across innings and cycles.
    seq = Column(Integer, nullable=False)

    cycle = Column(Integer, default=1, server_default="1", nullable=False)
    innings = Column(Integer, nullable=False)
    over_number = Column(Integer, nullable=False)
    ball_in_over = Column(Integer, nullable=False)

    # The batter is the striker, who faces the ball.
    batter = Column(String(100))
    non_striker = Column(String(100))
    bowler = Column(String(100))

    runs_batter = Column(Integer, default=0)
    extras = Column(Integer, default=0)
    extra_type = Column(String(20), nullable=True)

    total_runs = Column(Integer, default=0)

    is_legal = Column(Boolean, default=True)
    is_wicket = Column(Boolean, default=False)
    dismissal = Column(String(100))
    # Empty for a wicket means the scorer did not say who was run out.
    dismissed_player = Column(String(100))
    free_hit = Column(
        Boolean, default=False, server_default=false(), nullable=False
    )

    commentary = Column(Text, nullable=True)
    # scorer, basic or ai. Empty for balls saved before this was recorded.
    commentary_source = Column(String(10))
    commentary_seq = Column(Integer)  # set for AI lines only
    created_at = Column(DateTime(timezone=True), default=utc_now)

    __table_args__ = (
        UniqueConstraint("match_id", "seq", name="unique_match_sequence"),
        Index("ix_balls_match_cycle_innings", "match_id", "cycle", "innings"),
        Index(
            "ix_balls_commentary_seq", "match_id", "commentary_seq",
            unique=True
        ),
    )


class CommentaryJob(Base):
    """A ball waiting for an AI line. See app/commentator.py."""
    __tablename__ = "commentary_jobs"

    # One job per ball, so a ball cannot be queued twice.
    ball_id = Column(
        Integer, ForeignKey("balls.id"), primary_key=True,
        autoincrement=False
    )
    match_id = Column(String(50), ForeignKey("matches.id"), nullable=False)
    created_ms = Column(BigInteger, nullable=False)
    claimed_until_ms = Column(BigInteger, default=0, nullable=False)
    claim = Column(String(40))


class Prediction(Base):
    __tablename__ = "predictions"

    id = Column(Integer, primary_key=True, index=True)
    match_id = Column(String(50), ForeignKey("matches.id"), nullable=False)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)

    cycle = Column(Integer, default=1, server_default="1", nullable=False)
    innings = Column(Integer, nullable=False)
    over = Column(Integer, nullable=False)
    bucket = Column(String(10), nullable=False)

    points = Column(Integer, default=0)
    scored = Column(Boolean, default=False)

    created_at = Column(DateTime(timezone=True), default=utc_now)

    __table_args__ = (
        UniqueConstraint(
            "match_id", "user_id", "cycle", "innings", "over",
            name="unique_user_prediction_per_over"
        ),
        Index(
            "ix_predictions_over", "match_id", "cycle", "innings", "over"
        ),
    )


class ChatMessage(Base):
    __tablename__ = "chat_messages"

    id = Column(Integer, primary_key=True, index=True)
    match_id = Column(String(50), ForeignKey("matches.id"), nullable=False)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)

    # Counts up from 1 within each match.
    seq = Column(Integer, nullable=False)

    text = Column(Text, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utc_now)

    __table_args__ = (
        UniqueConstraint("match_id", "seq", name="unique_chat_sequence"),
    )


class ChatCounter(Base):
    """The newest chat number of each match that has any chat."""
    __tablename__ = "chat_counters"

    match_id = Column(
        String(50), ForeignKey("matches.id"), primary_key=True
    )
    last_seq = Column(Integer, nullable=False)


class ChatAttempt(Base):
    """When a fan recently tried to post. The text is never kept here."""
    __tablename__ = "chat_attempts"

    id = Column(Integer, primary_key=True)
    user_id = Column(
        Integer, ForeignKey("users.id"), nullable=False, index=True
    )
    at_ms = Column(BigInteger, nullable=False)


class QuestionAttempt(Base):
    """When a user recently asked a question. The text is never kept."""
    __tablename__ = "question_attempts"

    id = Column(Integer, primary_key=True)
    user_id = Column(
        Integer, ForeignKey("users.id"), nullable=False, index=True
    )
    at_ms = Column(BigInteger, nullable=False)


class MatchPlayer(Base):
    __tablename__ = "match_players"

    id = Column(Integer, primary_key=True)
    match_id = Column(String(50), ForeignKey("matches.id"), nullable=False)

    team = Column(Integer, nullable=False)  # 1 or 2
    position = Column(Integer, nullable=False)  # batting order, 1 to 11
    name = Column(String(100), nullable=False)
    is_bowler = Column(Boolean, nullable=False)

    __table_args__ = (
        UniqueConstraint(
            "match_id", "team", "position", name="unique_player_position"
        ),
        UniqueConstraint(
            "match_id", "team", "name", name="unique_player_name"
        ),
    )


class Simulation(Base):
    """A match being scored automatically. See app/simulator.py."""
    __tablename__ = "simulations"

    match_id = Column(
        String(50), ForeignKey("matches.id"), primary_key=True
    )
    status = Column(String(20), nullable=False)  # running, finished, failed
    interval_ms = Column(Integer, nullable=False)
    balls_left = Column(Integer)  # empty means until the match ends

    # The server process scoring this match, and when its claim runs out.
    owner = Column(String(40))
    lease_until_ms = Column(BigInteger, default=0, nullable=False)
    error = Column(String(300))
