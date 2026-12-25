from typing import Optional, Literal

from pydantic import BaseModel, Field, ConfigDict


# AUTHENTICATION SCHEMAS

class SignupRequest(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    email: str = Field(min_length=5, max_length=255)
    password: str = Field(min_length=8, max_length=128)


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

class MatchCreate(BaseModel):
    id: str = Field(min_length=1, max_length=50)
    team1: str = Field(min_length=2, max_length=100)
    team2: str = Field(min_length=2, max_length=100)
    status: str = "upcoming"
    current_innings: int = Field(default=1, ge=1, le=2)


class MatchUpdate(BaseModel):
    team1: Optional[str] = Field(default=None, min_length=2, max_length=100)
    team2: Optional[str] = Field(default=None, min_length=2, max_length=100)
    status: Optional[str] = None
    current_innings: Optional[int] = Field(default=None, ge=1, le=2)


class MatchResponse(BaseModel):
    id: str
    team1: str
    team2: str
    status: str
    current_innings: int

    model_config = ConfigDict(from_attributes=True)


# BALL-BY-BALL SCORING SCHEMAS

class BallCreate(BaseModel):
    innings: int = Field(ge=1, le=2)
    batter: str = Field(min_length=1, max_length=100)
    bowler: str = Field(min_length=1, max_length=100)

    runs_batter: int = Field(default=0, ge=0, le=6)
    extras: int = Field(default=0, ge=0)

    extra_type: Optional[
        Literal["wide", "no_ball", "bye", "leg_bye"]
    ] = None

    is_wicket: bool = False
    dismissal: Optional[str] = Field(default=None, max_length=100)
    commentary: Optional[str] = None


class BallResponse(BaseModel):
    id: int
    match_id: str
    seq: int
    innings: int
    over_number: int
    ball_in_over: int

    batter: Optional[str]
    bowler: Optional[str]

    runs_batter: int
    extras: int
    total_runs: int

    is_legal: bool
    is_wicket: bool
    dismissal: Optional[str]
    commentary: Optional[str]

    model_config = ConfigDict(from_attributes=True)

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
