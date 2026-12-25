"""The rules for ending an innings and deciding a match.

These are plain calculations with no database access.
"""
from dataclasses import dataclass
from typing import Literal, Optional

WICKETS_PER_INNINGS = 10
BALLS_PER_OVER = 6

EndReason = Literal["target_reached", "all_out", "overs_complete"]


@dataclass(frozen=True)
class InningsTotals:
    deliveries: int = 0
    runs: int = 0
    wickets: int = 0
    legal_balls: int = 0


def chase_target(first: InningsTotals) -> Optional[int]:
    """Runs needed to win, or None if the first innings was never played."""
    return first.runs + 1 if first.deliveries else None


def innings_end_reason(
    totals: InningsTotals,
    overs_limit: int,
    target: Optional[int] = None,
) -> Optional[EndReason]:
    """Why the innings is over, or None while it is still going."""
    # Checked first: a win off the last ball is still a win.
    if target is not None and totals.runs >= target:
        return "target_reached"
    if totals.wickets >= WICKETS_PER_INNINGS:
        return "all_out"
    if totals.legal_balls >= overs_limit * BALLS_PER_OVER:
        return "overs_complete"
    return None


def _count(number: int, noun: str) -> str:
    return f"{number} {noun}" if number == 1 else f"{number} {noun}s"


def match_result(
    team1: str,
    team2: str,
    first: InningsTotals,
    second: InningsTotals,
    overs_limit: int,
) -> str:
    """Describe the result of a finished match. Team 1 batted first."""
    target = chase_target(first)
    reason = innings_end_reason(second, overs_limit, target)

    if target is None or reason is None:
        # An admin closed the match before the chase was decided.
        return "No result"
    if reason == "target_reached":
        left = WICKETS_PER_INNINGS - second.wickets
        return f"{team2} won by {_count(left, 'wicket')}"
    if second.runs == first.runs:
        return "Match tied"
    return f"{team1} won by {_count(first.runs - second.runs, 'run')}"
