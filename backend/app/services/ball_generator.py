"""Makes up the next delivery of a simulated match."""
import random
from typing import Optional

from app.schemas import BallCreate
from app.services.player_rules import InningsState, overs_left_for

# Roughly how often each thing happens in a T20 match, in percent.
OUTCOMES = {
    "dot": 33, "one": 36, "two": 8, "three": 1, "four": 10, "six": 5,
    "wide": 3, "no_ball": 1, "bye": 0.5, "leg_bye": 1.5, "wicket": 5,
}
BATTER_RUNS = {"dot": 0, "one": 1, "two": 2, "three": 3, "four": 4, "six": 6}
DISMISSALS = {
    "Caught": 58, "Bowled": 19, "LBW": 10, "Run out": 8, "Stumped": 4,
    "Hit wicket": 1,
}


def _pick(rng: random.Random, weights: dict) -> str:
    return rng.choices(list(weights), list(weights.values()))[0]


def choose_batters(
    state: InningsState, batting: list[str]
) -> tuple[str, str]:
    waiting = [name for name in batting if name not in state.batted]
    striker = state.striker or waiting.pop(0)
    non_striker = state.non_striker or waiting.pop(0)
    return striker, non_striker


def choose_bowler(
    state: InningsState, bowling: list[tuple[str, bool]], overs_limit: int,
    rng: random.Random
) -> str:
    """`bowling` lists each player's name and whether they are a bowler."""
    if state.over_bowler:
        return state.over_bowler

    # Other players only bowl if every bowler has used up their overs.
    for wanted in (True, False):
        overs_left = {
            name: overs_left_for(state, name, overs_limit)
            for name, is_bowler in bowling
            if is_bowler is wanted and name != state.previous_bowler
        }
        most = max(overs_left.values(), default=0)
        if most:
            # Using whoever has most overs left means nobody is ever stuck
            # having to bowl two overs in a row.
            return rng.choice(
                [name for name, left in overs_left.items() if left == most])
    raise ValueError("No bowler has any overs left")


def next_ball(
    innings: int, state: InningsState, free_hit: bool, batting: list[str],
    bowling: list[tuple[str, bool]], overs_limit: int, rng: random.Random
) -> BallCreate:
    striker, non_striker = choose_batters(state, batting)
    ball = {
        "innings": innings,
        "batter": striker,
        "non_striker": non_striker,
        "bowler": choose_bowler(state, bowling, overs_limit, rng),
    }

    outcome = _pick(rng, OUTCOMES)
    if outcome in BATTER_RUNS:
        ball["runs_batter"] = BATTER_RUNS[outcome]
    elif outcome == "wide":
        ball.update(extra_type="wide", extras=rng.choice([0, 0, 0, 0, 1, 4]))
    elif outcome == "no_ball":
        ball.update(
            extra_type="no_ball", runs_batter=rng.choice([0, 0, 1, 1, 4, 6]))
    elif outcome in ("bye", "leg_bye"):
        ball.update(extra_type=outcome, extras=rng.choice([1, 1, 1, 2, 4]))
    else:
        kind = "Run out" if free_hit else _pick(rng, DISMISSALS)
        ball.update(is_wicket=True, dismissal=kind)
        if kind == "Run out":
            ball["runs_batter"] = rng.choice([0, 0, 1])
            ball["dismissed_player"] = rng.choice([striker, non_striker])

    return BallCreate(**ball)


# The demo teams and players are invented, so no real person is given
# statistics they never made.
DEMO_TEAMS = ("Chennai Chargers", "Mumbai Mariners")
DEMO_LINEUPS = (
    ["Arjun Velan", "Karthik Rajan", "Dev Malhotra", "Sameer Kulkarni",
     "Nikhil Suresh", "Rohan Iyengar", "Imran Sheikh", "Vikram Selvam",
     "Joel Fernandes", "Harish Mani", "Tarun Bose"],
    ["Aditya Sawant", "Kabir Menon", "Yash Thakkar", "Manav Desai",
     "Farhan Qureshi", "Pranav Joshi", "Siddharth Rane", "Ravi Gokhale",
     "Neel Bhandari", "Omkar Pawar", "Zubin Daruwala"],
)
FIRST_BOWLER = 6  # numbers 6 to 11 in the batting order bowl


def default_lineup(team: int, team_name: Optional[str]) -> list[dict]:
    """The demo players, or "<team name> Player 1" to 11 for other matches."""
    names = DEMO_LINEUPS[team - 1] if team_name is None else [
        f"{team_name[:80]} Player {number}" for number in range(1, 12)
    ]
    return [
        {"team": team, "position": position, "name": name,
         "is_bowler": position >= FIRST_BOWLER}
        for position, name in enumerate(names, start=1)
    ]
