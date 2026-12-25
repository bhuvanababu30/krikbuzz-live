"""Who may bat, bowl and be out. Plain calculations, no database access.

The free-hit rule applies to every match. The other rules need to know the
players, so they apply to matches that have line-ups.
"""
from dataclasses import dataclass, field
from typing import Iterable, Optional

BALLS_PER_OVER = 6
FREE_HIT_DISMISSALS = {"run out", "obstructing the field"}


class RuleError(ValueError):
    """A delivery that breaks the playing conditions."""


def is_free_hit(previous_ball) -> bool:
    """A free hit follows a no-ball, and is carried over by a wide."""
    if previous_ball is None:
        return False
    return previous_ball.extra_type == "no_ball" or (
        previous_ball.extra_type == "wide" and previous_ball.free_hit
    )


def check_free_hit(free_hit: bool, dismissal_kind: Optional[str]) -> None:
    if free_hit and dismissal_kind and (
        dismissal_kind not in FREE_HIT_DISMISSALS
    ):
        raise RuleError(f"A batter cannot be out {dismissal_kind} on a free hit")


@dataclass
class InningsState:
    """What the deliveries so far tell us about the next one."""
    legal_balls: int = 0
    # Best guess at who faces next. None means a new batter is due.
    striker: Optional[str] = None
    non_striker: Optional[str] = None
    batted: set = field(default_factory=set)
    dismissed: set = field(default_factory=set)
    overs_by_bowler: dict = field(default_factory=dict)
    over_bowler: Optional[str] = None      # set while an over is in progress
    previous_bowler: Optional[str] = None  # bowled the last completed over


def read_innings(balls: Iterable) -> InningsState:
    state = InningsState()
    for ball in balls:
        state.batted |= {ball.batter, ball.non_striker}

        if state.over_bowler is None:
            state.over_bowler = ball.bowler
            state.overs_by_bowler[ball.bowler] = (
                state.overs_by_bowler.get(ball.bowler, 0) + 1
            )

        striker, non_striker = ball.batter, ball.non_striker
        # Batters change ends after an odd number of completed runs.
        if (ball.runs_batter + ball.extras) % 2:
            striker, non_striker = non_striker, striker

        if ball.is_wicket:
            state.dismissed.add(ball.dismissed_player)
            if striker == ball.dismissed_player:
                striker = None
            else:
                non_striker = None

        if ball.is_legal:
            state.legal_balls += 1
            if state.legal_balls % BALLS_PER_OVER == 0:
                striker, non_striker = non_striker, striker
                state.previous_bowler = state.over_bowler
                state.over_bowler = None

        state.striker, state.non_striker = striker, non_striker
    return state


def overs_left_for(state: InningsState, bowler: str, overs_limit: int) -> int:
    """How many more overs this bowler may start.

    Each bowler gets a fifth of the overs. If they do not divide evenly, the
    spare overs go to different bowlers: 17 overs is 4, 4, 3, 3 and 3.
    """
    share, spare = divmod(overs_limit, 5)
    bowled = state.overs_by_bowler.get(bowler, 0)
    spares_used = sum(
        1 for name, overs in state.overs_by_bowler.items()
        if overs > share and name != bowler
    )
    allowed = share + (1 if spares_used < spare else 0)
    return max(allowed - bowled, 0)


def check_players(state: InningsState, data, batting: list[str],
                  bowling: list[str], overs_limit: int) -> None:
    """Raise RuleError unless these players may take part in the delivery."""
    pair = [data.batter, data.non_striker]

    if data.non_striker is None:
        raise RuleError("This match has line-ups, so enter the non-striker")
    for name in pair:
        if name not in batting:
            raise RuleError(f"{name} is not in the batting line-up")
        if name in state.dismissed:
            raise RuleError(f"{name} is already out")

    not_out = {state.striker, state.non_striker} - {None}
    for name in not_out:
        if name not in pair:
            raise RuleError(f"{name} is not out and must stay in")
    for name in pair:
        if name in state.batted and name not in not_out:
            raise RuleError(f"{name} has already batted")

    if data.bowler not in bowling:
        raise RuleError(f"{data.bowler} is not in the bowling line-up")
    if state.over_bowler is not None:
        if data.bowler != state.over_bowler:
            raise RuleError(f"{state.over_bowler} must finish the over")
    elif data.bowler == state.previous_bowler:
        raise RuleError(f"{data.bowler} cannot bowl two overs in a row")
    elif not overs_left_for(state, data.bowler, overs_limit):
        raise RuleError(f"{data.bowler} has no overs left")

    if data.is_wicket and data.dismissed_player is None:
        raise RuleError("Say which batter was run out")
