import re
import unicodedata
from datetime import datetime, timezone
from typing import Annotated, Literal, Optional

from pydantic import (
    AfterValidator, BaseModel, BeforeValidator, ConfigDict, Field, field_validator,
    model_validator
)


# AUTHENTICATION SCHEMAS

EMAIL_PATTERN = re.compile(r"[^@\s]+@[^@\s.]+(\.[^@\s.]+)+")


class SignupRequest(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    email: str = Field(min_length=5, max_length=255)
    password: str = Field(min_length=8, max_length=128)

    @field_validator("name", mode="before")
    @classmethod
    def strip_name(cls, value):
        return value.strip() if isinstance(value, str) else value

    @field_validator("email")
    @classmethod
    def check_email(cls, value: str) -> str:
        value = value.strip().lower()
        if not EMAIL_PATTERN.fullmatch(value):
            raise ValueError("Enter a valid email address")
        return value

    @field_validator("password")
    @classmethod
    def check_password(cls, value: str) -> str:
        # bcrypt only uses the first 72 bytes and cannot store NUL.
        if len(value.encode("utf-8")) > 72:
            raise ValueError("Password must be 72 bytes or shorter")
        if "\x00" in value:
            raise ValueError("Password contains an invalid character")
        return value


class LoginRequest(BaseModel):
    email: str
    password: str


class UserResponse(BaseModel):
    id: int
    name: str
    email: str
    role: str


class AuthResponse(BaseModel):
    token: str
    user: UserResponse


# MATCH SCHEMAS

def _lowercase(value):
    return value.strip().lower() if isinstance(value, str) else value


MatchStatus = Annotated[
    Literal["upcoming", "live", "completed"],
    BeforeValidator(_lowercase)
]


class MatchCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    # The ID is used in URLs, so only URL-safe characters are allowed.
    id: str = Field(min_length=1, max_length=50, pattern=r"^[A-Za-z0-9_-]+$")
    team1: str = Field(min_length=2, max_length=100)
    team2: str = Field(min_length=2, max_length=100)
    status: MatchStatus = "upcoming"
    current_innings: int = Field(default=1, ge=1, le=2)
    overs_limit: int = Field(default=20, ge=1, le=50)


class MatchUpdate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    team1: Optional[str] = Field(default=None, min_length=2, max_length=100)
    team2: Optional[str] = Field(default=None, min_length=2, max_length=100)
    status: Optional[MatchStatus] = None
    current_innings: Optional[int] = Field(default=None, ge=1, le=2)
    overs_limit: Optional[int] = Field(default=None, ge=1, le=50)

    @field_validator("*")
    @classmethod
    def reject_null(cls, value):
        # Fields may be left out, but not cleared.
        if value is None:
            raise ValueError("This field cannot be null")
        return value


class MatchResponse(BaseModel):
    id: str
    team1: str
    team2: str
    status: str
    current_innings: int
    overs_limit: int
    cycle: int

    model_config = ConfigDict(from_attributes=True)


# MATCH SUMMARY SCHEMAS

class InningsSummary(BaseModel):
    innings: int
    batting_team: str
    runs: int
    wickets: int
    legal_balls: int
    overs: str
    completed: bool
    # target_reached, all_out or overs_complete. Empty while the innings is
    # going, or if an admin closed it early.
    end_reason: Optional[str]


class MatchSummaryResponse(BaseModel):
    match_id: str
    cycle: int
    status: str
    current_innings: int
    overs_limit: int
    innings: list[InningsSummary]

    # Set once the second innings starts.
    target: Optional[int]
    # Set only while the chase is on.
    runs_required: Optional[int]
    balls_remaining: Optional[int]
    # Set once the match is over.
    result: Optional[str]


# PREDICTION SCHEMAS

class PredictionCreate(BaseModel):
    innings: int = Field(ge=1, le=2)
    over: int = Field(ge=1)  # the first over is 1
    bucket: Literal["0-5", "6-10", "11+"]


class PredictionResponse(BaseModel):
    id: int
    match_id: str
    cycle: int
    innings: int
    over: int
    bucket: str
    points: int
    scored: bool

    model_config = ConfigDict(from_attributes=True)


class MyPredictions(BaseModel):
    match_id: str
    cycle: int
    predictions: list[PredictionResponse]


class LeaderboardEntry(BaseModel):
    rank: int
    user_id: int
    name: str
    points: int
    predictions: int
    scored: int
    exact: int


class LeaderboardResponse(BaseModel):
    match_id: str
    cycle: int
    leaderboard: list[LeaderboardEntry]


# CHAT SCHEMAS

def _as_utc(value: datetime) -> datetime:
    # SQLite does not store the time zone.
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


class ChatCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    text: str = Field(min_length=1, max_length=500)

    @field_validator("text")
    @classmethod
    def check_text(cls, value: str) -> str:
        if "\x00" in value:
            raise ValueError("The message contains an invalid character")
        if all(
            unicodedata.category(char) in ("Cf", "Cc", "Zs", "Zl", "Zp")
            for char in value
        ):
            raise ValueError("The message is empty")
        return value


class ChatResponse(BaseModel):
    chat_seq: int
    match_id: str
    user_id: int
    user_name: str
    text: str
    created_at: Annotated[datetime, AfterValidator(_as_utc)]


class ChatHistory(BaseModel):
    messages: list[ChatResponse]


# ASK THE MATCH SCHEMAS

class AskRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    question: str = Field(min_length=3, max_length=300)
    # Leave out for the current cycle, or name one in the question.
    cycle: Optional[int] = Field(default=None, ge=1)

    @field_validator("question")
    @classmethod
    def check_question(cls, value: str) -> str:
        if not any(char.isalnum() for char in value):
            raise ValueError("Ask a question in words")
        return value


class AskResponse(BaseModel):
    answer: str


# LINE-UP AND SIMULATION SCHEMAS

class Player(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, from_attributes=True)

    name: str = Field(min_length=1, max_length=100)
    is_bowler: bool = False


class Lineups(BaseModel):
    """Both teams in batting order."""
    team1: list[Player] = Field(min_length=11, max_length=11)
    team2: list[Player] = Field(min_length=11, max_length=11)

    @model_validator(mode="after")
    def check_players(self):
        names = [player.name for player in self.team1 + self.team2]
        if len(set(names)) != len(names):
            raise ValueError("Every player needs a different name")
        for team in (self.team1, self.team2):
            if sum(player.is_bowler for player in team) < 5:
                raise ValueError("Each team needs at least 5 bowlers")
        return self


class SimulateRequest(BaseModel):
    # Leave `balls` out to play until the match ends.
    balls: Optional[int] = Field(default=None, ge=1, le=1000)
    interval_seconds: float = Field(default=2.0, ge=0.2, le=10)


class SimulationResponse(BaseModel):
    match_id: str
    status: str
    interval_seconds: float
    balls_left: Optional[int]
    error: Optional[str]
    already_running: bool = False


# BALL-BY-BALL SCORING SCHEMAS

# Ways to be out on any fair delivery.
DISMISSALS = {
    "bowled", "caught", "caught and bowled", "lbw", "stumped",
    "hit wicket", "run out", "obstructing the field",
}
DISMISSALS_BY_EXTRA = {
    "wide": {"stumped", "hit wicket", "run out", "obstructing the field"},
    "no_ball": {"run out", "obstructing the field"},
    "bye": {"run out", "obstructing the field"},
    "leg_bye": {"run out", "obstructing the field"},
}
# Completed runs only count alongside these dismissals.
DISMISSALS_WITH_RUNS = {"run out", "obstructing the field"}


class BallCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    innings: int = Field(ge=1, le=2)
    batter: str = Field(min_length=1, max_length=100)
    bowler: str = Field(min_length=1, max_length=100)

    runs_batter: int = Field(default=0, ge=0, le=6)

    # Runs on top of the automatic one-run penalty for a wide or no-ball.
    extras: int = Field(default=0, ge=0, le=6)

    extra_type: Optional[
        Literal["wide", "no_ball", "bye", "leg_bye"]
    ] = None

    non_striker: Optional[str] = Field(
        default=None, min_length=1, max_length=100
    )

    is_wicket: bool = False
    dismissal: Optional[str] = Field(default=None, max_length=100)
    # Only needed for a run out. Otherwise it is always the striker.
    dismissed_player: Optional[str] = Field(
        default=None, min_length=1, max_length=100
    )
    commentary: Optional[str] = Field(default=None, max_length=1000)

    @property
    def dismissal_kind(self) -> Optional[str]:
        """The dismissal in one spelling, such as "run out"."""
        if not self.dismissal:
            return None
        return self.dismissal.lower().replace("_", " ")

    @model_validator(mode="after")
    def check_cricket_rules(self):
        if self.non_striker == self.batter:
            raise ValueError("The two batters must be different")

        if self.extra_type == "wide" and self.runs_batter > 0:
            raise ValueError("Batter runs cannot be recorded on a wide")

        if self.extra_type in ["bye", "leg_bye"]:
            if self.runs_batter > 0:
                raise ValueError(
                    "Byes and leg-byes cannot be counted as batter runs"
                )
            if self.extras == 0:
                raise ValueError("Enter at least 1 bye or leg-bye run")

        if self.extras > 0 and self.extra_type is None:
            raise ValueError("Please specify the extra type")

        if not self.is_wicket:
            if self.dismissal:
                raise ValueError("Dismissal type requires a wicket")
            if self.dismissed_player:
                raise ValueError("A dismissed player requires a wicket")
            return self

        if not self.dismissal:
            raise ValueError("Please specify the dismissal type")

        kind = self.dismissal_kind
        if kind not in DISMISSALS:
            raise ValueError("Unknown dismissal type")

        if kind not in DISMISSALS_BY_EXTRA.get(self.extra_type, DISMISSALS):
            raise ValueError(
                f"A batter cannot be out {kind} on this type of delivery"
            )

        if kind not in DISMISSALS_WITH_RUNS and (
            self.runs_batter or self.extras
        ):
            raise ValueError(f"Runs cannot be scored when out {kind}")

        if kind not in DISMISSALS_WITH_RUNS:
            if self.dismissed_player not in (None, self.batter):
                raise ValueError(f"Only the striker can be out {kind}")
            self.dismissed_player = self.batter
        elif self.dismissed_player and self.dismissed_player not in (
            self.batter, self.non_striker
        ):
            raise ValueError("The dismissed player is not batting")

        return self


class BallResponse(BaseModel):
    id: int
    match_id: str
    seq: int
    cycle: int
    innings: int
    over_number: int
    ball_in_over: int

    batter: Optional[str]
    non_striker: Optional[str]
    bowler: Optional[str]

    runs_batter: int
    extras: int
    extra_type: Optional[str]
    total_runs: int

    is_legal: bool
    is_wicket: bool
    dismissal: Optional[str]
    dismissed_player: Optional[str]
    free_hit: bool
    commentary: Optional[str]
    # scorer, basic or ai
    commentary_source: Optional[str]

    model_config = ConfigDict(from_attributes=True)


class BallListResponse(BaseModel):
    balls: list[BallResponse]


# LIVE SCORE RESPONSE SCHEMA

class LiveScoreResponse(BaseModel):
    match_id: str

    batting_team: str
    bowling_team: str

    innings: int

    total_runs: int
    wickets: int

    legal_balls: int
    overs: str

    extras: int
    wides: int
    no_balls: int
    byes: int
    leg_byes: int

    run_rate: float


# PLAYER BATTING STATISTICS SCHEMA

class BattingStatsResponse(BaseModel):
    match_id: str
    innings: int
    batter: str
    runs: int
    balls_faced: int
    fours: int
    sixes: int
    strike_rate: float
    is_out: bool
    dismissal: Optional[str]


# PLAYER BOWLING STATISTICS SCHEMA

class BowlingStatsResponse(BaseModel):
    match_id: str
    innings: int
    bowler: str
    legal_balls: int
    overs: str
    runs_conceded: int
    wickets: int
    wides: int
    no_balls: int
    economy: float


# BALL-BY-BALL COMMENTARY RESPONSE SCHEMA

class CommentaryResponse(BaseModel):
    match_id: str
    innings: int
    seq: int
    over: str

    batter: str
    bowler: str

    runs: int
    total_runs: int

    event: str
    commentary: str
    commentary_source: str
