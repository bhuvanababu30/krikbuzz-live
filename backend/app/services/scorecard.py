"""Works out scorecards from deliveries. No database access."""
from dataclasses import dataclass
from typing import Iterable, Optional

from app.services.match_rules import InningsTotals

# Only these dismissals are credited to the bowler.
CREDITED_DISMISSALS = {
    "bowled", "caught", "caught and bowled", "lbw", "stumped", "hit wicket",
}
# Either batter can be out these ways.
EITHER_BATTER_DISMISSALS = {"run out", "obstructing the field"}


def dismissal_kind(ball) -> str:
    return (ball.dismissal or "").strip().lower().replace("_", " ")


def who_is_out(ball) -> Optional[str]:
    """The batter who is out, or None if the scorer did not say."""
    if ball.dismissed_player:
        return ball.dismissed_player
    if dismissal_kind(ball) in EITHER_BATTER_DISMISSALS:
        return None
    return ball.batter


def count(number: int, noun: str) -> str:
    return f"{number} {noun}" if number == 1 else f"{number} {noun}s"


def overs_text(legal_balls: int) -> str:
    return f"{legal_balls // 6}.{legal_balls % 6}"


def _rate(amount: int, balls: int, per: int) -> float:
    return round(amount / balls * per, 2) if balls else 0.0


@dataclass
class Batting:
    name: str
    runs: int = 0
    balls: int = 0
    fours: int = 0
    sixes: int = 0
    out: Optional[str] = None  # how, for example "caught"

    @property
    def strike_rate(self) -> float:
        return _rate(self.runs, self.balls, 100)

    def __str__(self):
        return (
            f"{self.name} {count(self.runs, 'run')} off "
            f"{count(self.balls, 'ball')}, {count(self.fours, 'four')}, "
            f"{self.sixes} {'six' if self.sixes == 1 else 'sixes'}, "
            f"strike rate {self.strike_rate}, "
            f"{'out ' + self.out if self.out else 'not out'}")


@dataclass
class Bowling:
    name: str
    legal_balls: int = 0
    runs: int = 0
    wickets: int = 0
    wides: int = 0
    no_balls: int = 0

    @property
    def economy(self) -> float:
        return _rate(self.runs, self.legal_balls, 6)

    def __str__(self):
        return (
            f"{self.name} {count(self.wickets, 'wicket')} for "
            f"{count(self.runs, 'run')} in {overs_text(self.legal_balls)} "
            f"overs, economy {self.economy}")


def totals(balls: Iterable) -> InningsTotals:
    balls = list(balls)
    return InningsTotals(
        deliveries=len(balls),
        runs=sum(ball.total_runs for ball in balls),
        wickets=sum(bool(ball.is_wicket) for ball in balls),
        legal_balls=sum(bool(ball.is_legal) for ball in balls),
    )


def batting_card(balls: Iterable) -> dict[str, Batting]:
    """Everyone who has batted, in the order they came in."""
    card: dict[str, Batting] = {}
    for ball in balls:
        for name in (ball.batter, ball.non_striker):
            if name:
                card.setdefault(name, Batting(name))
        if ball.batter:
            batter = card[ball.batter]
            batter.runs += ball.runs_batter
            batter.balls += ball.extra_type != "wide"
            batter.fours += ball.runs_batter == 4
            batter.sixes += ball.runs_batter == 6
        if ball.is_wicket and (name := who_is_out(ball)):
            card.setdefault(name, Batting(name)).out = (
                dismissal_kind(ball) or "out")
    return card


def bowling_card(balls: Iterable) -> dict[str, Bowling]:
    card: dict[str, Bowling] = {}
    for ball in balls:
        if not ball.bowler:
            continue
        bowler = card.setdefault(ball.bowler, Bowling(ball.bowler))
        bowler.legal_balls += bool(ball.is_legal)
        # Byes and leg-byes are not charged to the bowler.
        if ball.extra_type in ("bye", "leg_bye"):
            bowler.runs += ball.total_runs - ball.extras
        else:
            bowler.runs += ball.total_runs
        if ball.extra_type == "wide":
            bowler.wides += ball.total_runs - ball.runs_batter
        elif ball.extra_type == "no_ball":
            bowler.no_balls += ball.total_runs - ball.runs_batter
        if ball.is_wicket and dismissal_kind(ball) in CREDITED_DISMISSALS:
            bowler.wickets += 1
    return card
