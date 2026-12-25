"""Reads a match from the database and describes it as a list of facts.

Ask the Match answers only from these facts, whether or not the AI is used.
"""
import re
from dataclasses import dataclass, field
from typing import Optional

from sqlalchemy import case, func
from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.models import Ball, Match
from app.services.commentary import basic_line
from app.services.match_rules import WICKETS_PER_INNINGS, InningsTotals
from app.services.player_rules import InningsState, read_innings
from app.services.scorecard import (
    Batting, Bowling, batting_card, bowling_card, count, overs_text, totals,
    who_is_out
)
from app.services.scoring import (
    describe_match, get_lineup, is_stored, resolve_stored_cycle
)

LAST_BALLS = 6
OLD_RESULTS = 10
MAX_CYCLES = 2  # read in full for one question

ORDINALS = {
    word: number for number, word in enumerate(
        "first second third fourth fifth sixth seventh eighth ninth tenth"
        .split(), 1)
}
_NUMBER = r"#?(\d{1,6})(?:st|nd|rd|th)?"
PREVIOUS = re.compile(
    r"\b(previous|last|earlier|prior|past)\s+(match|game|cycle)\b", re.I)
NAMED_CYCLE = re.compile(
    rf"\b(?:cycle|game|match)\s+(?:number\s+)?{_NUMBER}\b"
    rf"|\b{_NUMBER}\s+(?:cycle|game|match)\b"
    rf"|\b({'|'.join(ORDINALS)})\s+(?:cycle|game|match)\b", re.I)
NAMED_OVER = re.compile(
    rf"\bover\s+(?:number\s+)?{_NUMBER}\b|\b{_NUMBER}\s+over\b"
    rf"|\b({'|'.join(ORDINALS)})\s+over\b", re.I)


@dataclass
class Innings:
    number: int
    team: str
    bowling_team: str
    summary: dict
    balls: list[Ball]
    batting: dict[str, Batting]
    bowling: dict[str, Bowling]
    state: InningsState
    in_progress: bool
    overs_limit: int

    @property
    def started(self) -> bool:
        return bool(self.balls)

    @property
    def score(self) -> str:
        return (f"{self.summary['runs']}/{self.summary['wickets']} "
                f"in {self.summary['overs']} overs")

    @property
    def run_rate(self) -> float:
        legal = self.summary["legal_balls"]
        return round(self.summary["runs"] / legal * 6, 2) if legal else 0.0


@dataclass
class Cycle:
    number: int
    is_current: bool
    summary: dict
    innings: list[Innings]

    @property
    def live_innings(self) -> Optional[Innings]:
        return next((i for i in self.innings if i.in_progress), None)


@dataclass
class MatchData:
    match: Match
    version: tuple  # changes whenever the facts do
    cycles: list[Cycle]  # the one asked about comes first
    line_ups: dict[str, list[str]]
    old_results: dict[int, str]
    missing_cycle: Optional[str] = None
    over: Optional[int] = None
    everyone: set[str] = field(default_factory=set)


def _found(match: re.Match) -> int:
    value = next(group for group in match.groups() if group)
    return ORDINALS.get(value.lower()) or int(value)


def cycles_asked_for(question: str, match: Match) -> tuple[list[int], Optional[str]]:
    """The cycles a question names, and a message if one does not exist."""
    named = [_found(found) for found in NAMED_CYCLE.finditer(question)]
    if PREVIOUS.search(question):
        if match.cycle == 1:
            return [], "There is no previous cycle of this match stored."
        named.append(match.cycle - 1)
    for number in named:
        if not 1 <= number <= match.cycle:
            return [], (
                f"There is no cycle {number} of this match stored. "
                f"It is on cycle {match.cycle}.")
    return list(dict.fromkeys(named)), None


def load_match(
    match_id: str, question: str, cycle: Optional[int] = None
) -> Optional[MatchData]:
    """Read what the question needs, or None if there is no such match."""
    with SessionLocal() as db:
        match = db.get(Match, match_id)
        if match is None:
            return None
        # Read up to one fixed ball, as more may be bowled meanwhile.
        last_seq = match.last_seq
        if cycle is not None:
            wanted, missing = [resolve_stored_cycle(db, match, cycle)], None
        else:
            wanted, missing = cycles_asked_for(question, match)
            for number in wanted:
                if not is_stored(db, match, number):
                    missing = (f"There is no cycle {number} of this match "
                               "stored any more.")
        # The current one helps with questions that compare.
        wanted = list(dict.fromkeys([*wanted, match.cycle]))[:MAX_CYCLES]

        line_ups = {
            team: [player.name for player in get_lineup(db, match_id, number)]
            for number, team in ((1, match.team1), (2, match.team2))
        }
        over = NAMED_OVER.search(question)
        data = MatchData(
            match=match,
            version=(match_id, match.created_at, last_seq, match.cycle,
                     match.current_innings, match.status),
            cycles=[_read_cycle(db, match, number, last_seq)
                    for number in wanted],
            line_ups={team: names for team, names in line_ups.items() if names},
            old_results=_old_results(db, match),
            missing_cycle=missing,
            over=_found(over) if over else None,
        )
        data.everyone = {match.team1, match.team2}.union(
            *line_ups.values(),
            *(card for each in data.cycles for innings in each.innings
              for card in (innings.batting, innings.bowling)))
        return data


def _read_cycle(
    db: Session, match: Match, number: int, last_seq: int
) -> Cycle:
    balls = db.query(Ball).filter(
        Ball.match_id == match.id, Ball.cycle == number, Ball.seq <= last_seq
    ).order_by(Ball.seq).all()
    split = [[b for b in balls if b.innings == n] for n in (1, 2)]
    summary = describe_match(match, number, totals(split[0]), totals(split[1]))
    teams = (match.team1, match.team2)
    return Cycle(
        number=number,
        is_current=number == match.cycle,
        summary=summary,
        innings=[
            Innings(
                number=n + 1, team=teams[n], bowling_team=teams[1 - n],
                summary=summary["innings"][n], balls=split[n],
                batting=batting_card(split[n]), bowling=bowling_card(split[n]),
                state=read_innings(split[n]),
                in_progress=(
                    summary["status"] == "live"
                    and summary["current_innings"] == n + 1
                    and summary["innings"][n]["end_reason"] is None),
                overs_limit=match.overs_limit,
            ) for n in (0, 1)
        ],
    )


def _old_results(db: Session, match: Match) -> dict[int, str]:
    rows = db.query(
        Ball.cycle, Ball.innings, func.count(Ball.id),
        func.coalesce(func.sum(Ball.total_runs), 0),
        func.count(case((Ball.is_wicket.is_(True), 1))),
        func.count(case((Ball.is_legal.is_(True), 1))),
    ).filter(
        Ball.match_id == match.id, Ball.cycle < match.cycle,
        Ball.cycle >= match.cycle - OLD_RESULTS
    ).group_by(Ball.cycle, Ball.innings).all()
    found = {(row[0], row[1]): InningsTotals(*row[2:]) for row in rows}
    nothing = InningsTotals()
    return {
        cycle: describe_match(
            match, cycle, found.get((cycle, 1), nothing),
            found.get((cycle, 2), nothing))["result"]
        for cycle in sorted({row[0] for row in rows}, reverse=True)
    }


# Sentences shared by the facts given to the AI and the built-in answers.

def at_the_crease(innings: Innings) -> str:
    if not innings.in_progress:
        return "Nobody is batting right now."
    state = innings.state
    if not innings.started:
        return f"{innings.team} are batting, but no ball has been bowled yet."
    batters = [
        f"{innings.batting[name].name} "
        f"({count(innings.batting[name].runs, 'run')} off "
        f"{count(innings.batting[name].balls, 'ball')}"
        f"{', on strike' if name == state.striker else ''})"
        for name in (state.striker, state.non_striker)
        if name and name in innings.batting
    ]
    if not batters:
        return f"{innings.team} are batting. The next batter is not recorded yet."
    text = f"{innings.team} are batting: {' and '.join(batters)}."
    if innings.state.dismissed and len(batters) == 1:
        text += " A new batter is due."
    return text


def now_bowling(innings: Innings) -> str:
    if not innings.in_progress:
        return "Nobody is bowling right now."
    if not innings.started:
        return f"{innings.bowling_team} are bowling, but no ball has been bowled yet."
    name = innings.state.over_bowler
    if name:
        return f"{innings.bowling[name]} so far, and is bowling now."
    last = innings.balls[-1].bowler
    return (f"The next over has not started. {last} bowled the last one: "
            f"{innings.bowling[last]}.")


def chase(cycle: Cycle) -> str:
    summary = cycle.summary
    if summary["target"] is None:
        return "There is no target yet, because the first innings is not over."
    text = f"{cycle.innings[1].team} are chasing a target of {summary['target']}."
    if summary["runs_required"] is None:
        return text.replace("are chasing", "were chasing")
    balls = summary["balls_remaining"]
    text += (f" They need {count(summary['runs_required'], 'run')} from "
             f"{count(balls, 'ball')}")
    if balls:
        text += (", a required run rate of "
                 f"{round(summary['runs_required'] / balls * 6, 2)}")
    return text + "."


def result(cycle: Cycle) -> str:
    if cycle.summary["result"]:
        return f"Result: {cycle.summary['result']}."
    if cycle.summary["status"] == "upcoming":
        return "The match has not started, so there is no result yet."
    return "The match is still in progress, so there is no result yet."


def best(innings: Innings, card: str) -> list:
    """The top run scorers or wicket takers. Several, if they are level."""
    if card == "batting":
        players = innings.batting.values()
        top = max((p.runs for p in players), default=0)
        return [p for p in players if top and p.runs == top]
    players = innings.bowling.values()
    top = max((p.wickets for p in players), default=0)
    return [p for p in players if top and p.wickets == top]


def _innings_facts(innings: Innings, over: Optional[int]) -> list[str]:
    team = innings.team
    if not innings.started:
        return [f"{team} have not batted yet."]
    summary = innings.summary
    legal = summary["legal_balls"]
    extras = sum(b.total_runs - b.runs_batter for b in innings.balls)
    facts = [
        f"{team} score: {innings.score}, run rate {innings.run_rate}, "
        f"extras {extras}, "
        f"fours {sum(p.fours for p in innings.batting.values())}, "
        f"sixes {sum(p.sixes for p in innings.batting.values())}.",
    ]
    if innings.in_progress:
        stand = innings.balls
        for index, ball in enumerate(innings.balls):
            if ball.is_wicket:
                stand = innings.balls[index + 1:]
        partnership = totals(stand)
        facts += [
            f"At the crease: {at_the_crease(innings)}",
            f"Bowling: {now_bowling(innings)}",
            f"{team} have {WICKETS_PER_INNINGS - summary['wickets']} wickets "
            f"left and {overs_text(max(innings.overs_limit * 6 - legal, 0))} overs left.",
            f"Current partnership: {partnership.runs} runs off "
            f"{partnership.legal_balls} legal balls.",
        ]
    else:
        reason = (summary["end_reason"] or "closed early").replace("_", " ")
        facts.append(f"{team} innings is over: {reason}.")

    for card, title in (("batting", "top scorer"), ("bowling", "most wickets")):
        if top := best(innings, card):
            side = team if card == "batting" else innings.bowling_team
            facts.append(f"{side} {title}: {'; '.join(map(str, top))}.")
    facts += [f"{team} batting: {p}." for p in innings.batting.values()]
    facts += [f"{innings.bowling_team} bowling: {p}."
              for p in innings.bowling.values()]

    runs = wickets = 0
    for ball in innings.balls:
        runs += ball.total_runs
        if ball.is_wicket:
            wickets += 1
            facts.append(
                f"{team} wicket {wickets}: "
                f"{who_is_out(ball) or 'a batter (not recorded who)'} out at "
                f"{runs}/{wickets}, over {ball.over_number}."
                f"{ball.ball_in_over}, bowler {ball.bowler}.")

    def ball_fact(ball):
        return (f"{team} ball {ball.over_number}.{ball.ball_in_over}: "
                f"{ball.bowler} to {ball.batter}. {basic_line(ball)}")

    if over is not None:
        # Overs are counted from 1 in speech, and from 0 in the database.
        asked = [b for b in innings.balls if b.over_number == over - 1]
        if asked:
            t = totals(asked)
            facts.append(
                f"{team} over number {over}: {count(t.runs, 'run')}, "
                f"{count(t.wickets, 'wicket')}, bowler {asked[0].bowler}.")
            facts += [ball_fact(ball) for ball in asked]
        else:
            facts.append(f"{team} have no balls recorded in over number {over}.")
    if innings.in_progress or innings.number == 2:
        facts += [f"Recent: {ball_fact(b)}" for b in innings.balls[-LAST_BALLS:]]
    return facts


def header(data: MatchData) -> str:
    match = data.match
    return (f"{match.team1} v {match.team2}, {match.overs_limit} overs a "
            f"side. {match.team1} bat first. Status: {match.status}. "
            f"Current cycle: {match.cycle}.")


def list_facts(data: MatchData) -> list[str]:
    facts = []
    for cycle in data.cycles:
        name = f"Cycle {cycle.number}"
        name += " (current)" if cycle.is_current else " (finished earlier)"
        lines = []
        for innings in cycle.innings:
            lines += _innings_facts(innings, data.over)
        lines += [chase(cycle), result(cycle)]
        facts += [f"{name}: {line}" for line in lines]
    facts += [f"{team} line-up: {', '.join(names)}."
              for team, names in data.line_ups.items()]
    facts += [f"Result of cycle {number}: {text}."
              for number, text in data.old_results.items()]
    return facts
