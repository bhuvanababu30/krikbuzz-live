"""Unit tests for the pure match rules. No database is involved."""
import pytest

from app.services.match_rules import (
    InningsTotals, chase_target, innings_end_reason, match_result
)


def totals(runs=0, wickets=0, balls=0, deliveries=None):
    return InningsTotals(
        deliveries=balls if deliveries is None else deliveries,
        runs=runs, wickets=wickets, legal_balls=balls)


@pytest.mark.parametrize("innings, target, reason", [
    (totals(50, 9, 119), None, None),
    (totals(50, 10, 60), None, "all_out"),
    (totals(50, 9, 120), None, "overs_complete"),
    (totals(99, 9, 119), 100, None),
    (totals(100, 0, 30), 100, "target_reached"),
    (totals(103, 0, 30), 100, "target_reached"),
    # A win off the final ball, or as the last wicket falls, is a win.
    (totals(100, 5, 120), 100, "target_reached"),
    (totals(100, 10, 90), 100, "target_reached"),
    (totals(99, 5, 120), 100, "overs_complete"),
])
def test_innings_end_reason(innings, target, reason):
    assert innings_end_reason(innings, 20, target) == reason


def test_target():
    assert chase_target(totals(150, 5, 120)) == 151
    # All out for nought still sets a target of 1.
    assert chase_target(totals(0, 10, 10)) == 1
    assert chase_target(totals()) is None


@pytest.mark.parametrize("second, result", [
    (totals(151, 4, 100), "B won by 6 wickets"),
    (totals(151, 9, 100), "B won by 1 wicket"),
    (totals(150, 3, 120), "Match tied"),
    (totals(150, 10, 90), "Match tied"),
    (totals(149, 3, 120), "A won by 1 run"),
    (totals(100, 10, 90), "A won by 50 runs"),
    (totals(100, 3, 60), "No result"),
    (totals(), "No result"),
])
def test_match_result(second, result):
    assert match_result("A", "B", totals(150, 5, 120), second, 20) == result


def test_no_result_without_a_first_innings():
    assert match_result("A", "B", totals(), totals(10, 0, 120), 20) == (
        "No result")
