"""Ask the Match: answers come from stored data, or say they cannot."""
import json
import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pytest

from ai_mock import FAILURES, said
from app import commentator as worker
from app.config import settings
from app.database import SessionLocal
from app.services import ask as ask_service, scoring
from app.services.match_facts import list_facts, load_match

UNAVAILABLE = ask_service.NOT_AVAILABLE
NOT_NOW = ask_service.CANNOT_ANSWER_NOW


def send(match, question="Who is batting?", fan=None, **fields):
    return match.client.post(
        f"/api/matches/{match.id}/ask", headers=fan or match.fan,
        json={"question": question, **fields})


@pytest.fixture
def ask(match, make_fans):
    """Ask as a new user each time, so the rate limit does not interfere."""
    def get_answer(question, **fields):
        response = send(match, question, make_fans("Asker")[0], **fields)
        assert response.status_code == 200, response.text
        assert set(response.json()) == {"answer"}
        return response.json()["answer"]
    return get_answer


def play_some(match, **teams):
    """Chennai 13/1 after 1.0 overs, with Asha 11 not out."""
    asha = {"batter": "Asha Rao", "non_striker": "Bala Iyer",
            "bowler": "Kiran Das", **teams}
    bala = {**asha, "batter": "Bala Iyer", "non_striker": "Asha Rao"}
    match.ball(**asha, runs_batter=4)
    match.ball(**asha, runs_batter=6)
    match.ball(**asha, runs_batter=1)
    match.ball(**bala, runs_batter=1)
    match.ball(**asha, extra_type="wide")
    match.ball(**asha)
    match.ball(**asha, is_wicket=True, dismissal="Run out",
               dismissed_player="Bala Iyer")


def shown_facts(request):
    """The numbered facts in a request, as {fact: number}."""
    text = request["messages"][0]["content"]
    lines = text.split("Facts:\n")[1].split("\n\nQuestion:")[0].splitlines()
    return {line.split(". ", 1)[1]: int(line.split(".")[0]) for line in lines}


def answering(text, *cites, can_answer=True):
    """Claude replies with `text`, citing the facts that contain `cites`."""
    def reply(request):
        facts = shown_facts(request)
        return said({"can_answer": can_answer, "answer": text, "facts": [
            next(n for fact, n in facts.items() if cite in fact)
            for cite in cites]})
    return reply


# The endpoint

def test_login_is_needed(client, match, admin):
    url = f"/api/matches/{match.id}/ask"
    body = {"question": "What is the score?"}
    assert client.post(url, json=body).status_code == 401
    assert client.post(url, json=body, headers={
        "Authorization": "Bearer nonsense"}).status_code == 401
    assert client.post(url, json=body, headers=admin).status_code == 200
    assert send(match).status_code == 200


@pytest.mark.parametrize("question", ["", "  ", "Hi", "???", "x" * 301, None])
def test_bad_questions(match, question):
    assert send(match, question).status_code == 422


def test_unknown_match_and_cycle(client, fan, match):
    assert client.post("/api/matches/missing/ask", headers=fan, json={
        "question": "What is the score?"}).status_code == 404
    assert send(match, cycle=2).status_code == 404


def test_questions_are_limited(match, make_fans):
    [fan, other] = make_fans("Asker", "Other")
    codes = [send(match, fan=fan).status_code for _ in range(21)]
    assert codes == [200] * 20 + [429]
    refused = send(match, fan=fan)
    assert 1 <= int(refused.headers["retry-after"]) <= 60
    assert send(match, fan=other).status_code == 200


# Answers from the AI

def test_the_ai_sees_only_stored_facts(match, ask, ai_on):
    play_some(match)
    requests = ai_on(answering(
        "Asha Rao has 11 runs off 5 balls.", "batting: Asha Rao"))
    assert ask("How is Asha doing?") == "Asha Rao has 11 runs off 5 balls."

    [request] = requests
    assert request["model"] == settings.ai_model
    text = json.dumps(request)
    assert "Chennai score: 13/1 in 1.0 overs" in text
    assert "How is Asha doing?" in text
    assert "Asker" not in text and "@example.com" not in text


@pytest.mark.parametrize("text, cites, problem", [
    ("Asha Rao has 52 runs.", ["batting: Asha Rao"], "number"),
    ("Asha Rao has fifty runs.", ["batting: Asha Rao"], "number"),
    # Right for the match, but not for the fact it came from.
    ("Asha Rao has 13 runs.", ["batting: Asha Rao"], "number"),
    ("Kiran Das has 11 runs.", ["batting: Asha Rao"], "player or team"),
    ("Kiran has 11 runs.", ["batting: Asha Rao"], "player or team"),
    ("Asha is batting with Virat Kohli.", ["batting: Asha Rao"], "name"),
    ("Asha Rao is batting.", [], "no facts"),
    ("", ["batting: Asha Rao"], "length"),
    ("Asha Rao is an idiot.", ["batting: Asha Rao"], "abusive"),
])
def test_an_ungrounded_answer_is_thrown_away(
    match, ask, ai_on, caplog, text, cites, problem
):
    play_some(match)
    ai_on(answering(text, *cites))
    # The built-in answer, straight from the database, is given instead.
    assert ask("How many runs has Asha scored?").startswith(
        "Asha Rao 11 runs off 5 balls")
    assert problem in caplog.text


def test_a_fact_that_does_not_exist_is_rejected(match, ask, ai_on):
    play_some(match)
    ai_on(lambda _: said({
        "can_answer": True, "facts": [999], "answer": "Rain is coming."}))
    assert ask("Is it going to rain?") == NOT_NOW


def test_unavailable_information(match, ask, ai_on):
    play_some(match)
    ai_on(answering("", can_answer=False))
    for question in ("Who is the umpire?", "How many fans are here?"):
        assert ask(question) == UNAVAILABLE


def test_same_question_about_the_same_ball_is_asked_once(match, ask, ai_on):
    play_some(match)
    requests = ai_on(answering("Chennai are 13/1.", "Chennai score"))
    assert ask("What is the score?") == ask("what is  the SCORE?")
    assert len(requests) == 1
    match.ball(batter="Asha Rao", bowler="Other Bowler", runs_batter=2,
               commentary="Two")
    ask("What is the score?")
    assert len(requests) == 2


@pytest.mark.parametrize("reply, reason", FAILURES)
def test_ai_failures(match, ask, ai_on, caplog, monkeypatch, reply, reason):
    monkeypatch.setattr(settings, "ai_ask_timeout_seconds", 0.3)
    play_some(match)
    ai_on(reply)
    assert ask("What is the score?") == "Chennai: 13/1 in 1.0 overs."
    assert ask("Who will win the toss?") == NOT_NOW
    record = next(r for r in caplog.records if "AI answer" in r.message)
    assert record.levelno == logging.WARNING
    assert any(part in record.message for part in reason.split("|"))
    assert "test-key-value" not in caplog.text
    assert "toss" not in caplog.text


def test_slow_answers_do_not_delay_balls(match, make_fans, ai_on):
    waiting, release = threading.Semaphore(0), threading.Event()

    async def slow(request):
        waiting.release()
        while not release.is_set():
            await worker.asyncio.sleep(0.02)
        return said({"can_answer": False, "facts": [], "answer": ""})

    ai_on(slow)
    fans = make_fans(*[f"Fan {n}" for n in range(50)])
    with ThreadPoolExecutor(50) as pool, match.client.websocket_connect(
        f"/ws?matchId={match.id}&since=0"
    ) as ws:
        answers = [pool.submit(send, match, f"Question {n}?", fan)
                   for n, fan in enumerate(fans)]
        try:
            for _ in fans:
                assert waiting.acquire(timeout=20)
            for number in range(1, 4):
                started = time.monotonic()
                match.ball(commentary="Said")
                assert ws.receive_json()["seq"] == number
                assert time.monotonic() - started < 1
        finally:
            release.set()
        assert {a.result().status_code for a in answers} == {200}


# Built-in answers, used without a key

@pytest.mark.parametrize("question, expected", [
    ("Who is currently batting?",
     "Chennai are batting: Asha Rao (11 runs off 5 balls). "
     "A new batter is due."),
    ("Who is bowling?",
     "The next over has not started. Kiran Das bowled the last one: "
     "Kiran Das 0 wickets for 13 runs in 1.0 overs, economy 13.0."),
    ("What's the score?", "Chennai: 13/1 in 1.0 overs."),
    ("How many wickets have fallen?", "Chennai: 13/1 in 1.0 overs."),
    ("Who is the top scorer?",
     "Chennai: Asha Rao 11 runs off 5 balls, 1 four, 1 six, "
     "strike rate 220.0, not out."),
    ("Who has the most wickets?", "Mumbai: no wickets yet."),
    ("How many wickets has Kiran Das taken?",
     "Kiran Das 0 wickets for 13 runs in 1.0 overs, economy 13.0."),
    ("How many runs has Kiran Das scored?",
     "Kiran Das has not batted in this match, according to the stored data."),
    ("What happened on the last ball?", "Ball 0.6: Bala Iyer is out, run out."),
    ("How many sixes?", "Chennai: fours 1, sixes 1."),
    ("What is the target?",
     "There is no target yet, because the first innings is not over."),
    ("Who won?",
     "The match is still in progress, so there is no result yet."),
    # Not stored, or not clearly understood: never a guess.
    ("Who is the captain?", NOT_NOW),
    ("Who is the best batter?", NOT_NOW),
    ("Which batter has hit the most sixes?", NOT_NOW),
    ("Which bowler has the best economy?", NOT_NOW),
    ("How many overs are left?", NOT_NOW),
    ("Who will win?", NOT_NOW),
    ("What was the score when Bala got out?", NOT_NOW),
    # An unknown player must not be answered with the team's score.
    ("How many runs did Virat Kohli score?", NOT_NOW),
    ("how many runs did kohli score", NOT_NOW),
    ("What is Asha's strike rate?",
     "Asha Rao 11 runs off 5 balls, 1 four, 1 six, strike rate 220.0, "
     "not out."),
    ("What is the weather like?", NOT_NOW),
])
def test_built_in_answers(match, ask, question, expected):
    play_some(match)
    assert ask(question) == expected


def test_before_the_first_ball(match, ask):
    assert ask("What is the score?") == "No balls have been bowled yet."


# Cycles

@pytest.fixture
def replayed(client, admin, match):
    """The demo match: cycle 1 is over, and cycle 2 has just begun."""
    client.delete("/api/matches/demo?force=true", headers=admin)
    client.post("/api/matches", headers=admin, json={
        "id": "demo", "team1": "Chennai", "team2": "Mumbai",
        "status": "live", "overs_limit": 1}).raise_for_status()
    match.id = "demo"
    match.ball(batter="Old Hero", runs_batter=6)
    match.end_innings()
    match.ball(innings=2, batter="Chaser", runs_batter=4)
    match.ball(innings=2, batter="Chaser", runs_batter=4)
    with SessionLocal() as db:
        scoring.start_next_cycle(db, "demo")
    match.ball(batter="New Star", runs_batter=2)
    yield match
    client.delete("/api/matches/demo?force=true", headers=admin)


@pytest.mark.parametrize("question", [
    "Who won the previous match?", "Who won the last game?",
    "Who won cycle 1?", "Who won the first match?",
])
def test_previous_cycle(replayed, ask, question):
    assert ask(question) == "In cycle 1: Result: Mumbai won by 10 wickets."


def test_cycle_field_and_current_cycle(replayed, ask):
    assert ask("What is the score?") == "Chennai: 2/0 in 0.1 overs."
    assert ask("What is the score?", cycle=1) == (
        "In cycle 1: Chennai: 6/0 in 0.1 overs. Mumbai: 8/0 in 0.2 overs.")
    assert ask("How many runs did Old Hero score?") == NOT_NOW


def test_cycles_that_do_not_exist(replayed, match, ask):
    assert ask("Who won cycle 7?") == (
        "There is no cycle 7 of this match stored. It is on cycle 2.")


def test_no_previous_cycle(match, ask):
    play_some(match)
    assert ask("Who won the previous match?") == (
        "There is no previous cycle of this match stored.")


def test_the_ai_is_given_the_cycle_asked_about(replayed, ask, ai_on):
    requests = ai_on(answering(
        "In cycle 1, Mumbai won by 10 wickets.", "Result of cycle 1"))
    assert ask("Who won cycle 1?") == "In cycle 1, Mumbai won by 10 wickets."
    ask("Who is batting?")
    first, second = (list(shown_facts(r)) for r in requests)
    assert any("Cycle 1" in f and "Old Hero" in f for f in first)
    # Old cycles are only read in full when they are asked about.
    assert not any("Old Hero" in fact for fact in second)
    assert "Result of cycle 1: Mumbai won by 10 wickets." in second


# The facts themselves

def test_facts_agree_with_the_scorecard_endpoints(match):
    play_some(match)
    match.end_innings()
    play_some(match, innings=2)
    facts = "\n".join(list_facts(load_match(match.id, "over 1")))
    for innings, team in ((1, "Chennai"), (2, "Mumbai")):
        score = match.get("score", innings=innings)
        assert (f"{team} score: {score['total_runs']}/{score['wickets']} in "
                f"{score['overs']} overs, run rate {score['run_rate']}, "
                f"extras {score['extras']}") in facts
        for name in ("Asha Rao", "Bala Iyer"):
            s = match.get("batting-stats", batter=name, innings=innings)
            assert (f"{team} batting: {name} {s['runs']} run") in facts
            assert f"off {s['balls_faced']} ball" in facts
            assert f"strike rate {s['strike_rate']}, " in facts
        b = match.get("bowling-stats", bowler="Kiran Das", innings=innings)
        assert (f"Kiran Das {b['wickets']} wickets for {b['runs_conceded']} "
                f"runs in {b['overs']} overs, economy {b['economy']}") in facts
        assert f"{team} over number 1: 13 runs, 1 wicket" in facts
    summary = match.get("summary")
    assert f"chasing a target of {summary['target']}" in facts
    assert f"need {summary['runs_required']} run from" in facts
