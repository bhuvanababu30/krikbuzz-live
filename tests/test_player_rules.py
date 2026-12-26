import random
from types import SimpleNamespace

import pytest

from app.services.ball_generator import default_lineup, next_ball
from app.services.match_rules import InningsTotals, innings_end_reason
from app.services.player_rules import (
    InningsState, RuleError, check_free_hit, check_players, is_free_hit,
    overs_left_for, read_innings
)

BATTING = [player["name"] for player in default_lineup(1, "Bat")]
BOWLING = [player["name"] for player in default_lineup(2, "Bowl")]


# Whole innings from the simulator

def play_innings(overs_limit, seed):
    """Every ball is checked by the same rules used for admins."""
    rng = random.Random(seed)
    balls = []
    bowlers = [(p["name"], p["is_bowler"]) for p in default_lineup(2, "Bowl")]
    while True:
        legal = sum(ball.is_legal for ball in balls)
        totals = InningsTotals(
            len(balls), 0, sum(ball.is_wicket for ball in balls), legal)
        if innings_end_reason(totals, overs_limit):
            return balls
        state = read_innings(balls)
        free_hit = is_free_hit(balls[-1] if balls else None)
        data = next_ball(1, state, free_hit, BATTING, bowlers, overs_limit, rng)
        check_free_hit(free_hit, data.dismissal_kind)
        check_players(state, data, BATTING, BOWLING, overs_limit)
        balls.append(SimpleNamespace(
            **data.model_dump(), free_hit=free_hit, over_number=legal // 6,
            is_legal=data.extra_type not in ("wide", "no_ball")))


@pytest.mark.parametrize("overs_limit", [1, 2, 3, 5, 7, 17, 20, 50])
def test_simulated_innings_obey_the_rules(overs_limit):
    for seed in range(15):
        balls = play_innings(overs_limit, seed)

        # Checked again here, without using the code under test.
        bowlers = {}
        for ball in balls:
            bowlers.setdefault(ball.over_number, set()).add(ball.bowler)
        assert all(len(names) == 1 for names in bowlers.values())
        order = [bowlers[over].pop() for over in sorted(bowlers)]
        assert all(a != b for a, b in zip(order, order[1:]))
        assert max(order.count(name) for name in order) <= -(-overs_limit // 5)

        out = set()
        for ball in balls:
            assert not out & {ball.batter, ball.non_striker}
            if ball.is_wicket:
                assert ball.dismissed_player in (ball.batter, ball.non_striker)
                out.add(ball.dismissed_player)


def test_simulated_scores_are_realistic():
    innings = [play_innings(20, seed) for seed in range(100)]
    runs = [sum(b.runs_batter + b.extras + (not b.is_legal) for b in balls)
            for balls in innings]
    assert 120 < sum(runs) / len(runs) < 190
    kinds = {b.extra_type for balls in innings for b in balls}
    assert kinds == {None, "wide", "no_ball", "bye", "leg_bye"}
    out = {b.dismissal for balls in innings for b in balls}
    assert {"Bowled", "Caught", "LBW", "Run out", "Stumped"} <= out


@pytest.mark.parametrize("overs, allowances", [
    (20, [4] * 6), (5, [1] * 6), (17, [4, 4, 3, 3, 3]), (1, [1, 0, 0]),
])
def test_bowling_allowance(overs, allowances):
    state = InningsState()
    for number, allowed in enumerate(allowances):
        assert overs_left_for(state, str(number), overs) == allowed
        state.overs_by_bowler[str(number)] = allowed


# The same rules for an admin, through the API

def lineup(prefix):
    return [{"name": f"{prefix}{n}", "is_bowler": n > 5} for n in range(1, 12)]


LINEUPS = {"team1": lineup("A"), "team2": lineup("B")}


@pytest.fixture
def teams(match):
    response = match.client.put(
        f"/api/matches/{match.id}/lineups", json=LINEUPS, headers=match.admin)
    assert response.status_code == 200, response.text
    return match


def ball(batter="A1", non_striker="A2", bowler="B11", **fields):
    return {"batter": batter, "non_striker": non_striker, "bowler": bowler,
            **fields}


def rejected(match, reason, **fields):
    response = match.post_ball(**ball(**fields))
    assert response.status_code == 400, response.text
    assert reason in response.json()["detail"]


def bowl_over(match, bowler):
    for _ in range(6):
        match.ball(**ball(bowler=bowler))


def test_players_must_be_in_the_line_ups(teams):
    rejected(teams, "not in the batting", batter="Stranger")
    rejected(teams, "not in the bowling", bowler="A5")
    rejected(teams, "enter the non-striker", non_striker=None)
    assert teams.ball(**ball())["seq"] == 1


def test_dismissed_batter_cannot_return(teams):
    teams.ball(**ball(is_wicket=True, dismissal="Bowled"))
    rejected(teams, "A1 is already out", batter="A1", non_striker="A2")
    rejected(teams, "A2 is not out", batter="A3", non_striker="A4")
    teams.ball(**ball(batter="A3"))
    # Batters cannot be swapped without a wicket.
    rejected(teams, "not out and must stay", batter="A3", non_striker="A4")


def test_bowling_rules(teams):
    teams.client.put(f"/api/matches/{teams.id}", json={"overs_limit": 5},
                     headers=teams.admin)
    teams.ball(**ball(bowler="B11"))
    rejected(teams, "must finish the over", bowler="B10")
    for _ in range(5):
        teams.ball(**ball(bowler="B11"))
    rejected(teams, "two overs in a row", bowler="B11")
    bowl_over(teams, "B10")
    # Five overs means one each.
    rejected(teams, "no overs left", bowler="B11")


def test_run_out_is_given_to_the_right_batter(teams):
    out = {"is_wicket": True, "dismissal": "Run out"}
    rejected(teams, "which batter", **out)
    assert teams.post_ball(
        **ball(**out, dismissed_player="A5")).status_code == 422

    saved = teams.ball(**ball(**out, dismissed_player="A2"))
    assert saved["dismissed_player"] == "A2"
    rejected(teams, "A2 is already out")
    teams.ball(**ball(non_striker="A3"))
    teams.ball(**ball(batter="A3", non_striker="A1"))

    assert teams.get("batting-stats", batter="A1")["is_out"] is False
    assert teams.get("bowling-stats", bowler="B11")["wickets"] == 0
    assert "A2 is out" in teams.get("commentary")[0]["commentary"]


def test_only_the_striker_can_be_bowled(teams):
    fields = ball(is_wicket=True, dismissal="Bowled", dismissed_player="A2")
    assert teams.post_ball(**fields).status_code == 422
    teams.ball(**ball(is_wicket=True, dismissal="Bowled"))
    card = teams.get("batting-stats", batter="A1")
    assert (card["is_out"], card["dismissal"]) == (True, "Bowled")


def test_free_hit(match):
    """Applies to every match, with or without line-ups."""
    bowled = {"is_wicket": True, "dismissal": "Bowled"}
    assert match.ball(extra_type="no_ball")["free_hit"] is False
    assert match.post_ball(**bowled).status_code == 400
    # A wide does not use up the free hit.
    assert match.ball(extra_type="wide")["free_hit"] is True
    assert match.post_ball(
        extra_type="wide", is_wicket=True, dismissal="Stumped"
    ).status_code == 400
    assert match.ball(runs_batter=6)["free_hit"] is True
    assert match.ball(**bowled)["free_hit"] is False


def test_run_out_on_a_free_hit_is_allowed(match):
    match.ball(extra_type="no_ball")
    match.ball(is_wicket=True, dismissal="Run out")


def test_line_up_validation(client, admin, match):
    url = f"/api/matches/{match.id}/lineups"
    same = {"team1": lineup("A"), "team2": lineup("A")}
    short = {"team1": lineup("A")[:10], "team2": lineup("B")}
    no_bowlers = {"team1": lineup("A"), "team2": [
        {"name": f"B{n}"} for n in range(11)]}
    for body in (same, short, no_bowlers):
        assert client.put(url, json=body, headers=admin).status_code == 422
    match.ball()
    assert client.put(url, json=LINEUPS, headers=admin).status_code == 400


def test_line_ups_are_saved_in_order_and_kept_after_the_first_ball(
        teams, client, admin, fan):
    url = f"/api/matches/{teams.id}/lineups"
    assert client.get(url, headers=fan).json() == LINEUPS
    # They can be corrected until the first ball.
    swapped = {"team1": LINEUPS["team1"][::-1], "team2": LINEUPS["team2"]}
    assert client.put(url, json=swapped, headers=admin).status_code == 200
    assert client.get(url, headers=fan).json() == swapped

    teams.ball(**ball(batter="A11", non_striker="A10"))
    refused = client.put(url, json=LINEUPS, headers=admin)
    assert refused.status_code == 400
    assert "after the first ball" in refused.json()["detail"]
    assert client.get(url, headers=fan).json() == swapped
    assert len(teams.get("balls")["balls"]) == 1


def test_only_admins_can_set_line_ups(client, fan, match):
    url = f"/api/matches/{match.id}/lineups"
    assert client.put(url, json=LINEUPS, headers=fan).status_code == 403
    assert client.put(url, json=LINEUPS).status_code == 401
    assert client.get(url, headers=fan).json() == {"team1": [], "team2": []}


def test_rules_need_state():
    with pytest.raises(RuleError):
        check_free_hit(True, "caught")
    check_free_hit(False, "caught")
