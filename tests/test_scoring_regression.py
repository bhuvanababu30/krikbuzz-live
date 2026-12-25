"""Locks in the scoring behaviour that already worked before Step 1.

These tests were first run against the original, unmodified code.
"""
import pytest


@pytest.mark.parametrize("fields, total, legal", [
    ({"runs_batter": 0}, 0, True),
    ({"runs_batter": 1}, 1, True),
    ({"runs_batter": 4}, 4, True),
    ({"runs_batter": 6}, 6, True),
    ({"extra_type": "wide"}, 1, False),
    ({"extra_type": "wide", "extras": 4}, 5, False),
    ({"extra_type": "no_ball"}, 1, False),
    ({"extra_type": "no_ball", "runs_batter": 2}, 3, False),
    ({"extra_type": "bye", "extras": 2}, 2, True),
    ({"extra_type": "leg_bye", "extras": 2}, 2, True),
    ({"is_wicket": True, "dismissal": "Bowled"}, 0, True),
])
def test_single_delivery(match, fields, total, legal):
    ball = match.ball(**fields)
    assert (ball["total_runs"], ball["is_legal"]) == (total, legal)
    assert ball["seq"] == 1

    score = match.get("score")
    assert score["total_runs"] == total
    assert score["overs"] == ("0.1" if legal else "0.0")


def play_mixed_over(match):
    """One over containing every kind of delivery. 20 runs, 2 wickets."""
    for fields in [
        {"runs_batter": 4},
        {"extra_type": "wide"},
        {"extra_type": "wide", "extras": 1},
        {"extra_type": "no_ball", "runs_batter": 6},
        {"extra_type": "bye", "extras": 2},
        {"extra_type": "leg_bye", "extras": 3},
        {"is_wicket": True, "dismissal": "Run out"},
        {"is_wicket": True, "dismissal": "Bowled"},
        {"runs_batter": 1},
    ]:
        match.ball(**fields)


def test_scoreboard_totals(match):
    play_mixed_over(match)
    score = match.get("score")
    assert score == {
        "match_id": match.id, "batting_team": "Chennai",
        "bowling_team": "Mumbai", "innings": 1,
        "total_runs": 20, "wickets": 2, "legal_balls": 6, "overs": "1.0",
        "extras": 9, "wides": 3, "no_balls": 1, "byes": 2, "leg_byes": 3,
        "run_rate": 20.0,
    }


def test_batting_card(match):
    play_mixed_over(match)
    card = match.get("batting-stats", batter="Bat A")
    # The two wides are not balls faced; the no-ball is.
    assert card["runs"] == 11
    assert card["balls_faced"] == 7
    assert (card["fours"], card["sixes"]) == (1, 1)
    assert card["strike_rate"] == 157.14


def test_bowling_card(match):
    play_mixed_over(match)
    card = match.get("bowling-stats", bowler="Bowl A")
    # Byes and leg-byes are not charged; the run out is not credited.
    assert card["runs_conceded"] == 15
    assert card["wickets"] == 1
    assert card["overs"] == "1.0"
    assert (card["wides"], card["no_balls"]) == (3, 1)
    assert card["economy"] == 15.0


def test_overs_count_legal_balls_only(match):
    positions = []
    for fields in [{}, {"extra_type": "wide"}, {}, {}, {}, {}, {}, {}]:
        ball = match.ball(**fields)
        positions.append((ball["over_number"], ball["ball_in_over"]))
    # The wide shares position 2 with the ball bowled to replace it.
    assert positions == [
        (0, 1), (0, 2), (0, 2), (0, 3), (0, 4), (0, 5), (0, 6), (1, 1)
    ]
    assert match.get("score")["overs"] == "1.1"


def test_run_rate_uses_balls_not_decimal_overs(match):
    for _ in range(8):
        match.ball(runs_batter=1)
    assert match.get("score")["overs"] == "1.2"
    assert match.get("score")["run_rate"] == 6.0


def test_second_innings_is_scored_separately(match):
    match.ball(runs_batter=4)
    assert match.end_innings()["current_innings"] == 2
    ball = match.ball(innings=2, runs_batter=6, batter="Bat B")
    # The sequence carries on, but the over count starts again.
    assert (ball["seq"], ball["over_number"], ball["ball_in_over"]) == (2, 0, 1)

    assert match.get("score", innings=1)["total_runs"] == 4
    second = match.get("score", innings=2)
    assert second["total_runs"] == 6
    assert second["batting_team"] == "Mumbai"


def test_wrong_innings_and_completed_match_are_rejected(match):
    assert match.post_ball(innings=2).status_code == 400
    match.end_innings()
    assert match.end_innings()["status"] == "completed"
    assert match.post_ball(innings=2).status_code == 400


def test_commentary_events(match):
    play_mixed_over(match)
    events = [item["event"] for item in match.get("commentary", innings=1)]
    assert events == [
        "FOUR", "WIDE", "WIDE", "NO BALL", "2 RUN(S)", "3 RUN(S)",
        "WICKET", "WICKET", "1 RUN(S)",
    ]


def test_admin_commentary_is_kept(match):
    match.ball(commentary="What a start!")
    assert match.get("commentary", innings=1)[0]["commentary"] == "What a start!"
