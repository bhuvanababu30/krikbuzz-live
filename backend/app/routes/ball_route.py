from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Ball, Match, User
from app.schemas import (
    BallCreate,
    BallResponse,
    LiveScoreResponse,
    BattingStatsResponse,
    BowlingStatsResponse,
    CommentaryResponse
)
from app.auth import get_current_user, get_current_admin

router = APIRouter(prefix="/api/matches", tags=["Live Scoring"])


# ADD A NEW BALL
@router.post(
    "/{match_id}/balls",
    response_model=BallResponse,
    status_code=status.HTTP_201_CREATED
)
def add_ball(
    match_id: str,
    data: BallCreate,
    db: Session = Depends(get_db),
    current_admin: User = Depends(get_current_admin)
):
    match = db.query(Match).filter(
        Match.id == match_id
    ).first()

    if not match:
        raise HTTPException(status_code=404, detail="Match not found")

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

    extra_type = data.extra_type

    if extra_type == "wide" and data.runs_batter > 0:
        raise HTTPException(
            status_code=400,
            detail="Batter runs cannot be recorded on a wide"
        )

    if extra_type in ["bye", "leg_bye"] and data.runs_batter > 0:
        raise HTTPException(
            status_code=400,
            detail="Byes and leg-byes cannot be counted as batter runs"
        )

    if data.extras > 0 and extra_type is None:
        raise HTTPException(
            status_code=400,
            detail="Please specify the extra type"
        )

    if data.is_wicket and not data.dismissal:
        raise HTTPException(
            status_code=400,
            detail="Please specify the dismissal type"
        )

    if not data.is_wicket and data.dismissal:
        raise HTTPException(
            status_code=400,
            detail="Dismissal type requires a wicket"
        )

    penalty_runs = (
        1 if extra_type in ["wide", "no_ball"] else 0
    )

    total_runs = (
        data.runs_batter + data.extras + penalty_runs
    )

    is_legal = extra_type not in ["wide", "no_ball"]

    last_ball = (
        db.query(Ball)
        .filter(Ball.match_id == match_id)
        .order_by(Ball.seq.desc())
        .first()
    )

    seq = last_ball.seq + 1 if last_ball else 1

    previous_legal_balls = (
        db.query(Ball)
        .filter(
            Ball.match_id == match_id,
            Ball.innings == data.innings,
            Ball.is_legal.is_(True)
        )
        .count()
    )

    over_number = previous_legal_balls // 6
    ball_in_over = (previous_legal_balls % 6) + 1

    ball = Ball(
        match_id=match_id,
        seq=seq,
        innings=data.innings,
        over_number=over_number,
        ball_in_over=ball_in_over,
        batter=data.batter,
        bowler=data.bowler,
        runs_batter=data.runs_batter,
        extras=data.extras,
        extra_type=extra_type,
        total_runs=total_runs,
        is_legal=is_legal,
        is_wicket=data.is_wicket,
        dismissal=data.dismissal,
        commentary=data.commentary
    )

    db.add(ball)
    db.commit()
    db.refresh(ball)

    return ball


# GET BALL HISTORY
@router.get(
    "/{match_id}/balls",
    response_model=list[BallResponse]
)
def get_match_balls(
    match_id: str,
    innings: int = 1,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    match = db.query(Match).filter(
        Match.id == match_id
    ).first()

    if not match:
        raise HTTPException(status_code=404, detail="Match not found")

    if innings not in [1, 2]:
        raise HTTPException(status_code=400, detail="Invalid innings")

    balls = (
        db.query(Ball)
        .filter(
            Ball.match_id == match_id,
            Ball.innings == innings
        )
        .order_by(Ball.seq.asc())
        .all()
    )

    return balls


# GET LIVE SCORE
@router.get(
    "/{match_id}/score",
    response_model=LiveScoreResponse
)
def get_live_score(
    match_id: str,
    innings: int = 1,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    match = db.query(Match).filter(
        Match.id == match_id
    ).first()

    if not match:
        raise HTTPException(status_code=404, detail="Match not found")

    if innings not in [1, 2]:
        raise HTTPException(status_code=400, detail="Invalid innings")

    balls = (
        db.query(Ball)
        .filter(
            Ball.match_id == match_id,
            Ball.innings == innings
        )
        .order_by(Ball.seq.asc())
        .all()
    )

    total_runs = sum(ball.total_runs for ball in balls)

    wickets = sum(
        1 for ball in balls if ball.is_wicket
    )

    legal_balls = sum(
        1 for ball in balls if ball.is_legal
    )

    overs = f"{legal_balls // 6}.{legal_balls % 6}"

    extras = 0
    wides = 0
    no_balls = 0
    byes = 0
    leg_byes = 0

    for ball in balls:
        ball_extras = ball.total_runs - ball.runs_batter
        extras += ball_extras

        if ball.extra_type == "wide":
            wides += ball_extras

        elif ball.extra_type == "no_ball":
            no_balls += ball_extras

        elif ball.extra_type == "bye":
            byes += ball.extras

        elif ball.extra_type == "leg_bye":
            leg_byes += ball.extras

    if legal_balls > 0:
        run_rate = round(total_runs / (legal_balls / 6), 2)
    else:
        run_rate = 0.0

    # Temporary convention:
    # Team 1 bats in innings 1; Team 2 bats in innings 2.
    if innings == 1:
        batting_team = match.team1
        bowling_team = match.team2
    else:
        batting_team = match.team2
        bowling_team = match.team1

    return {
        "match_id": match_id,
        "batting_team": batting_team,
        "bowling_team": bowling_team,
        "innings": innings,
        "total_runs": total_runs,
        "wickets": wickets,
        "legal_balls": legal_balls,
        "overs": overs,
        "extras": extras,
        "wides": wides,
        "no_balls": no_balls,
        "byes": byes,
        "leg_byes": leg_byes,
        "run_rate": run_rate
    }


# GET INDIVIDUAL BATTING STATISTICS
@router.get(
    "/{match_id}/batting-stats",
    response_model=BattingStatsResponse
)
def get_batting_stats(
    match_id: str,
    batter: str,
    innings: int = 1,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    match = db.query(Match).filter(
        Match.id == match_id
    ).first()

    if not match:
        raise HTTPException(status_code=404, detail="Match not found")

    if innings not in [1, 2]:
        raise HTTPException(status_code=400, detail="Invalid innings")

    balls = (
        db.query(Ball)
        .filter(
            Ball.match_id == match_id,
            Ball.innings == innings,
            Ball.batter == batter
        )
        .all()
    )

    if not balls:
        raise HTTPException(
            status_code=404,
            detail="No batting records found for this player"
        )

    runs = sum(ball.runs_batter for ball in balls)

    balls_faced = sum(
        1 for ball in balls
        if ball.extra_type != "wide"
    )

    fours = sum(
        1 for ball in balls
        if ball.runs_batter == 4
    )

    sixes = sum(
        1 for ball in balls
        if ball.runs_batter == 6
    )

    if balls_faced > 0:
        strike_rate = round((runs / balls_faced) * 100, 2)
    else:
        strike_rate = 0.0

    return {
        "match_id": match_id,
        "innings": innings,
        "batter": batter,
        "runs": runs,
        "balls_faced": balls_faced,
        "fours": fours,
        "sixes": sixes,
        "strike_rate": strike_rate
    }


# GET INDIVIDUAL BOWLING STATISTICS
@router.get(
    "/{match_id}/bowling-stats",
    response_model=BowlingStatsResponse
)
def get_bowling_stats(
    match_id: str,
    bowler: str,
    innings: int = 1,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    match = db.query(Match).filter(
        Match.id == match_id
    ).first()

    if not match:
        raise HTTPException(status_code=404, detail="Match not found")

    if innings not in [1, 2]:
        raise HTTPException(status_code=400, detail="Invalid innings")

    balls = (
        db.query(Ball)
        .filter(
            Ball.match_id == match_id,
            Ball.innings == innings,
            Ball.bowler == bowler
        )
        .all()
    )

    if not balls:
        raise HTTPException(
            status_code=404,
            detail="No bowling records found for this player"
        )

    legal_balls = sum(
        1 for ball in balls if ball.is_legal
    )

    overs = f"{legal_balls // 6}.{legal_balls % 6}"

    # Byes and leg-byes are not charged to the bowler.
    runs_conceded = sum(
        ball.total_runs - (
            ball.extras
            if ball.extra_type in ["bye", "leg_bye"]
            else 0
        )
        for ball in balls
    )

    # Only these dismissals are credited to the bowler.
    credited_dismissals = {
        "bowled",
        "caught",
        "caught and bowled",
        "caught_and_bowled",
        "lbw",
        "stumped",
        "hit wicket",
        "hit_wicket"
    }

    wickets = sum(
        1 for ball in balls
        if ball.is_wicket
        and (ball.dismissal or "").lower() in credited_dismissals
    )

    wides = sum(
        ball.total_runs - ball.runs_batter
        for ball in balls
        if ball.extra_type == "wide"
    )

    no_balls = sum(
        ball.total_runs - ball.runs_batter
        for ball in balls
        if ball.extra_type == "no_ball"
    )

    if legal_balls > 0:
        economy = round(runs_conceded / (legal_balls / 6), 2)
    else:
        economy = 0.0

    return {
        "match_id": match_id,
        "innings": innings,
        "bowler": bowler,
        "legal_balls": legal_balls,
        "overs": overs,
        "runs_conceded": runs_conceded,
        "wickets": wickets,
        "wides": wides,
        "no_balls": no_balls,
        "economy": economy
    }


# GET BALL-BY-BALL COMMENTARY
@router.get(
    "/{match_id}/commentary",
    response_model=list[CommentaryResponse]
)
def get_match_commentary(
    match_id: str,
    innings: int = 1,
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

    if innings not in [1, 2]:
        raise HTTPException(
            status_code=400,
            detail="Invalid innings"
        )

    balls = (
        db.query(Ball)
        .filter(
            Ball.match_id == match_id,
            Ball.innings == innings
        )
        .order_by(Ball.seq.asc())
        .all()
    )

    commentary_list = []

    for ball in balls:

        # Identify the delivery event.
        if ball.is_wicket:
            event = "WICKET"

        elif ball.extra_type == "wide":
            event = "WIDE"

        elif ball.extra_type == "no_ball":
            event = "NO BALL"

        elif ball.runs_batter == 4:
            event = "FOUR"

        elif ball.runs_batter == 6:
            event = "SIX"

        elif ball.total_runs == 0:
            event = "DOT BALL"

        else:
            event = f"{ball.total_runs} RUN(S)"

        # Use admin commentary when available.
        # Otherwise, generate basic commentary.
        if ball.commentary:
            description = ball.commentary

        elif ball.is_wicket:
            description = (
                f"{ball.batter} is out. "
                f"Dismissal: {ball.dismissal}."
            )

        elif ball.extra_type == "wide":
            description = "Wide ball. Extra run awarded."

        elif ball.extra_type == "no_ball":
            description = "No-ball. Penalty run awarded."

        elif ball.runs_batter == 4:
            description = f"{ball.batter} hits a boundary."

        elif ball.runs_batter == 6:
            description = f"{ball.batter} hits a six."

        elif ball.total_runs == 0:
            description = "Dot ball. No runs scored."

        else:
            description = (
                f"{ball.batter} scores "
                f"{ball.total_runs} run(s)."
            )

        commentary_list.append({
            "match_id": ball.match_id,
            "innings": ball.innings,
            "seq": ball.seq,
            "over": f"{ball.over_number}.{ball.ball_in_over}",
            "batter": ball.batter,
            "bowler": ball.bowler,
            "runs": ball.runs_batter,
            "total_runs": ball.total_runs,
            "event": event,
            "commentary": description
        })

    return commentary_list
