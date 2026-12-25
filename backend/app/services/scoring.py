"""Saving deliveries and moving a match through its innings and cycles.

Everything that changes a match starts with `lock_match`, so changes to the
same match happen one at a time, even when several arrive together.
"""
import time
from typing import Optional

from fastapi import HTTPException
from sqlalchemy import case, func, update
from sqlalchemy.orm import Session

from app.config import settings
from app.models import (
    Ball, CommentaryJob, Match, MatchPlayer, Prediction, Simulation
)
from app.schemas import BallCreate
from app.services.ai import ai
from app.services.commentary import basic_line
from app.services.match_rules import (
    InningsTotals, chase_target, innings_end_reason, match_result
)
from app.services.prediction_rules import BUCKETS, points_for
from app.services.player_rules import (
    RuleError, check_free_hit, check_players, is_free_hit, read_innings
)

# The only match that is played again and again.
DEMO_MATCH_ID = "demo"


def lock_match(db: Session, match_id: str) -> Match:
    """Lock a match until the next commit or rollback, and read it fresh.

    Updating the row makes the database lock it (SQLite locks the whole
    file), so anyone else changing this match waits here for us to finish.
    """
    # End any earlier read so this transaction starts with the lock.
    db.rollback()

    found = db.execute(
        update(Match)
        .where(Match.id == match_id)
        .values(last_seq=Match.last_seq)
        .returning(Match.id)
        .execution_options(synchronize_session=False)
    ).scalar_one_or_none()

    if found is None:
        raise HTTPException(status_code=404, detail="Match not found")

    return db.get(Match, match_id, populate_existing=True)


def innings_totals(
    db: Session, match_id: str, cycle: int, innings: int
) -> InningsTotals:
    row = db.query(
        func.count(Ball.id),
        func.coalesce(func.sum(Ball.total_runs), 0),
        func.count(case((Ball.is_wicket.is_(True), 1))),
        func.count(case((Ball.is_legal.is_(True), 1))),
    ).filter(
        Ball.match_id == match_id,
        Ball.cycle == cycle,
        Ball.innings == innings
    ).one()
    return InningsTotals(*row)


def innings_balls(
    db: Session, match_id: str, cycle: int, innings: int
) -> list[Ball]:
    return db.query(Ball).filter(
        Ball.match_id == match_id,
        Ball.cycle == cycle,
        Ball.innings == innings
    ).order_by(Ball.seq).all()


def get_lineup(db: Session, match_id: str, team: int) -> list[MatchPlayer]:
    return db.query(MatchPlayer).filter(
        MatchPlayer.match_id == match_id,
        MatchPlayer.team == team
    ).order_by(MatchPlayer.position).all()


def require_manual_control(db: Session, match_id: str) -> None:
    """Refuse changes by hand while the simulator is scoring a match."""
    simulation = db.get(Simulation, match_id, populate_existing=True)
    if (
        settings.simulator_enabled
        and simulation is not None
        and simulation.status == "running"
    ):
        raise HTTPException(
            status_code=409,
            detail="This match is being scored by the simulator"
        )


def record_ball(db: Session, match_id: str, data: BallCreate) -> Ball:
    """Store a delivery entered by an admin."""
    try:
        match = lock_match(db, match_id)
        require_manual_control(db, match_id)
        ball = add_ball(db, match, data)
        db.commit()
    except Exception:
        db.rollback()
        raise

    db.refresh(ball)
    return ball


def add_ball(db: Session, match: Match, data: BallCreate) -> Ball:
    """Add one delivery, and end the innings or match if it decides it.

    The caller must hold the match lock, and then commit or roll back. The
    ball and any innings change are therefore saved together or not at all,
    and a rejected ball does not use up a sequence number.
    """
    match_id = match.id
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

    target = None
    if data.innings == 2:
        target = chase_target(innings_totals(db, match_id, match.cycle, 1))

    before = innings_totals(db, match_id, match.cycle, data.innings)
    if innings_end_reason(before, match.overs_limit, target):
        # Possible for matches scored before these rules existed.
        raise HTTPException(
            status_code=400,
            detail="This innings is already complete"
        )

    history = innings_balls(db, match_id, match.cycle, data.innings)
    free_hit = is_free_hit(history[-1] if history else None)
    batting = get_lineup(db, match_id, data.innings)
    bowling = get_lineup(db, match_id, 3 - data.innings)
    try:
        check_free_hit(free_hit, data.dismissal_kind)
        if batting and bowling:
            check_players(
                read_innings(history), data,
                [player.name for player in batting],
                [player.name for player in bowling],
                match.overs_limit
            )
    except RuleError as error:
        raise HTTPException(status_code=400, detail=str(error))

    is_legal = data.extra_type not in ["wide", "no_ball"]
    total_runs = data.runs_batter + data.extras + (0 if is_legal else 1)

    match.last_seq += 1
    match.status = "live"

    ball = Ball(
        match_id=match_id,
        cycle=match.cycle,
        seq=match.last_seq,
        innings=data.innings,
        over_number=before.legal_balls // 6,
        ball_in_over=(before.legal_balls % 6) + 1,
        batter=data.batter,
        non_striker=data.non_striker,
        bowler=data.bowler,
        runs_batter=data.runs_batter,
        extras=data.extras,
        extra_type=data.extra_type,
        total_runs=total_runs,
        is_legal=is_legal,
        is_wicket=data.is_wicket,
        dismissal=data.dismissal,
        dismissed_player=data.dismissed_player,
        free_hit=free_hit,
        commentary=data.commentary or None,
        commentary_source="scorer"
    )
    db.add(ball)
    if not ball.commentary:
        ball.commentary, ball.commentary_source = basic_line(ball), "basic"
        if ai.configured:
            # Only a note for later. The AI is asked by app/commentator.py.
            db.flush()
            db.add(CommentaryJob(
                ball_id=ball.id, match_id=match_id,
                created_ms=int(time.time() * 1000)))

    after = InningsTotals(
        deliveries=before.deliveries + 1,
        runs=before.runs + total_runs,
        wickets=before.wickets + int(data.is_wicket),
        legal_balls=before.legal_balls + int(is_legal),
    )
    innings_over = innings_end_reason(after, match.overs_limit, target)

    # An over also finishes when its innings does, even after a few balls.
    if innings_over or (is_legal and after.legal_balls % 6 == 0):
        _score_predictions(db, ball, total_runs + sum(
            earlier.total_runs for earlier in history
            if earlier.over_number == ball.over_number
        ))

    if innings_over:
        _finish_innings(match)

    return ball


def _score_predictions(db: Session, last_ball: Ball, runs: int) -> None:
    """Award points for the over that this ball finished."""
    db.execute(
        update(Prediction)
        .where(
            Prediction.match_id == last_ball.match_id,
            Prediction.cycle == last_ball.cycle,
            Prediction.innings == last_ball.innings,
            # Predictions count overs from 1, and balls from 0.
            Prediction.over == last_ball.over_number + 1,
            Prediction.scored.is_(False)
        )
        .values(
            scored=True,
            points=case(
                {bucket: points_for(bucket, runs) for bucket in BUCKETS},
                value=Prediction.bucket,
                else_=0
            )
        )
        .execution_options(synchronize_session=False)
    )


def _finish_innings(match: Match) -> None:
    if match.current_innings == 1:
        match.current_innings = 2
    else:
        match.status = "completed"


def complete_innings(db: Session, match_id: str) -> Match:
    """Close the current innings early, at an admin's request."""
    seen = db.get(Match, match_id)
    seen_position = seen and (seen.cycle, seen.current_innings, seen.status)

    try:
        match = lock_match(db, match_id)
        require_manual_control(db, match_id)

        if match.status == "completed":
            raise HTTPException(
                status_code=400,
                detail="This match is already completed"
            )

        # A ball may have ended the innings while we waited for the lock.
        # Continuing would close the next innings by mistake.
        if seen_position[:2] != (match.cycle, match.current_innings):
            raise HTTPException(
                status_code=409,
                detail="The innings has just changed. Refresh and try again."
            )

        _finish_innings(match)
        db.commit()
    except Exception:
        db.rollback()
        raise

    db.refresh(match)
    return match


def start_next_cycle(db: Session, match_id: str) -> Match:
    """Start the finished demo match again as a new cycle.

    Old balls are kept under their own cycle number, and `last_seq` is left
    alone so sequence numbers keep increasing.
    """
    try:
        match = lock_match(db, match_id)

        if match.id != DEMO_MATCH_ID:
            raise HTTPException(
                status_code=400,
                detail="Only the demo match can be replayed"
            )
        if match.status != "completed":
            raise HTTPException(
                status_code=400,
                detail="The match must finish before it is replayed"
            )

        advance_cycle(match)
        db.commit()
    except Exception:
        db.rollback()
        raise

    db.refresh(match)
    return match


def advance_cycle(match: Match) -> None:
    match.cycle += 1
    match.current_innings = 1
    match.status = "live"


def resolve_cycle(match: Match, cycle: Optional[int]) -> int:
    """Use the current cycle unless an earlier one is asked for."""
    if cycle is None:
        return match.cycle
    if not 1 <= cycle <= match.cycle:
        raise HTTPException(status_code=404, detail="Cycle not found")
    return cycle


def resolve_stored_cycle(
    db: Session, match: Match, cycle: Optional[int]
) -> int:
    """The same, but refuses an old demo game whose balls were cleaned up.

    Showing it as 0/0 would be wrong. See app/services/retention.py.
    """
    cycle = resolve_cycle(match, cycle)
    if not is_stored(db, match, cycle):
        raise HTTPException(404, "That game is no longer stored")
    return cycle


def is_stored(db: Session, match: Match, cycle: int) -> bool:
    return cycle == match.cycle or db.query(Ball.id).filter(
        Ball.match_id == match.id, Ball.cycle == cycle
    ).first() is not None


def summarise_match(db: Session, match: Match, cycle: int) -> dict:
    return describe_match(
        match, cycle, innings_totals(db, match.id, cycle, 1),
        innings_totals(db, match.id, cycle, 2))


def describe_match(
    match: Match, cycle: int, first: InningsTotals, second: InningsTotals
) -> dict:
    # Every cycle before the current one has finished.
    is_current = cycle == match.cycle
    status = match.status if is_current else "completed"
    current_innings = match.current_innings if is_current else 2
    completed = status == "completed"

    target = chase_target(first) if current_innings == 2 else None
    chasing = target is not None and not completed

    def innings_summary(number, team, totals, innings_target):
        return {
            "innings": number,
            "batting_team": team,
            "runs": totals.runs,
            "wickets": totals.wickets,
            "legal_balls": totals.legal_balls,
            "overs": f"{totals.legal_balls // 6}.{totals.legal_balls % 6}",
            "completed": completed or number < current_innings,
            "end_reason": innings_end_reason(
                totals, match.overs_limit, innings_target),
        }

    return {
        "match_id": match.id,
        "cycle": cycle,
        "status": status,
        "current_innings": current_innings,
        "overs_limit": match.overs_limit,
        "innings": [
            innings_summary(1, match.team1, first, None),
            innings_summary(2, match.team2, second, target),
        ],
        "target": target,
        "runs_required": max(target - second.runs, 0) if chasing else None,
        "balls_remaining": (
            max(match.overs_limit * 6 - second.legal_balls, 0)
            if chasing else None
        ),
        "result": match_result(
            match.team1, match.team2, first, second, match.overs_limit
        ) if completed else None,
    }
