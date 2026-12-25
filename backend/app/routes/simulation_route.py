from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.orm import Session

from app.auth import get_current_admin, get_current_user
from app.config import settings
from app.database import get_db
from app.models import Match, MatchPlayer, Simulation, User
from app.schemas import Lineups, SimulateRequest, SimulationResponse
from app.services.scoring import (
    get_lineup, lock_match, require_manual_control
)
from app.simulator import start_simulation, stop_simulation

router = APIRouter(prefix="/api/matches", tags=["Line-ups and Simulation"])


def _describe(simulation: Simulation, already_running: bool = False) -> dict:
    return {
        "match_id": simulation.match_id,
        "status": simulation.status,
        "interval_seconds": simulation.interval_ms / 1000,
        "balls_left": simulation.balls_left,
        "error": simulation.error,
        "already_running": already_running,
    }


# START A SIMULATION (ADMIN ONLY)
# The demo match always runs, so asking for it changes nothing and returns 200.
@router.post(
    "/{match_id}/simulate", response_model=SimulationResponse, status_code=202
)
def simulate(
    match_id: str,
    response: Response,
    data: Optional[SimulateRequest] = None,
    db: Session = Depends(get_db),
    current_admin: User = Depends(get_current_admin)
):
    if not settings.simulator_enabled:
        raise HTTPException(503, "The simulator is turned off on this server")
    simulation, already_running = start_simulation(
        db, match_id, data or SimulateRequest())
    if already_running:
        response.status_code = 200
    return _describe(simulation, already_running)


# CHECK A SIMULATION (ADMIN ONLY)
@router.get("/{match_id}/simulate", response_model=SimulationResponse)
def get_simulation(
    match_id: str,
    db: Session = Depends(get_db),
    current_admin: User = Depends(get_current_admin)
):
    simulation = db.get(Simulation, match_id)
    if simulation is None:
        raise HTTPException(404, "This match has not been simulated")
    return _describe(simulation)


# STOP A SIMULATION (ADMIN ONLY)
@router.delete("/{match_id}/simulate", response_model=SimulationResponse)
def stop(
    match_id: str,
    db: Session = Depends(get_db),
    current_admin: User = Depends(get_current_admin)
):
    return _describe(stop_simulation(db, match_id))


# SET BOTH LINE-UPS (ADMIN ONLY)
# Player and bowling rules are enforced for matches that have line-ups.
@router.put("/{match_id}/lineups", response_model=Lineups)
def set_lineups(
    match_id: str,
    data: Lineups,
    db: Session = Depends(get_db),
    current_admin: User = Depends(get_current_admin)
):
    match = lock_match(db, match_id)
    require_manual_control(db, match_id)
    if match.last_seq:
        raise HTTPException(400, "Line-ups cannot change after the first ball")

    db.query(MatchPlayer).filter(MatchPlayer.match_id == match_id).delete(
        synchronize_session=False)
    for team, players in ((1, data.team1), (2, data.team2)):
        for position, player in enumerate(players, start=1):
            db.add(MatchPlayer(
                match_id=match_id, team=team, position=position,
                name=player.name, is_bowler=player.is_bowler))
    db.commit()
    return data


# GET BOTH LINE-UPS (AUTHENTICATED USERS)
@router.get("/{match_id}/lineups")
def get_lineups(
    match_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
) -> dict:
    if db.get(Match, match_id) is None:
        raise HTTPException(404, "Match not found")
    return {
        f"team{team}": [
            {"name": player.name, "is_bowler": player.is_bowler}
            for player in get_lineup(db, match_id, team)
        ]
        for team in (1, 2)
    }
