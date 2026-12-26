"""The website in a real browser, with a real server and temporary database.

    python -m pytest frontend/e2e

Needs `npm install` in frontend/, and Chrome or Edge. The AI service is a
stand-in. E2E_SITE can name a folder that `build` has already filled. backend/krikbuzz.db and backend/.env's AI key are never used.
"""
import os
import shutil
import socket
import subprocess
import sys
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import pytest
from jose import jwt

from browser import PROGRAM, Browser, Page, wait_until

FRONTEND = Path(__file__).resolve().parent.parent
sys.path.append(str(FRONTEND.parent / "tests"))
from databases import new_database  # noqa: E402

BACKEND = FRONTEND.parent / "backend"
SECRET = uuid.uuid4().hex * 2
PASSWORD = "correct-horse-battery"
ANY_API = "http://api.invalid"

if PROGRAM is None or shutil.which("node") is None:
    pytest.skip("needs Node and Chrome or Edge", allow_module_level=True)


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def answers(url):
    try:
        return httpx.get(url).status_code == 200
    except httpx.TransportError:
        return False


def build(folder):
    """Build the website once. Each run then fills in its own server."""
    subprocess.run(
        ["node", "node_modules/vite/bin/vite.js", "build", "--outDir",
         str(folder), "--logLevel", "error"],
        cwd=FRONTEND, env={**os.environ, "VITE_API_URL": ANY_API}, check=True)
    return folder


class Site:
    """The backend, the built website and helpers to change matches."""

    def __init__(self, folder):
        self.api_port, web_port, ai_port = (free_port() for _ in range(3))
        self.api = f"http://127.0.0.1:{self.api_port}"
        self.url = f"http://127.0.0.1:{web_port}"
        self.env = {
            **os.environ, "JWT_SECRET_KEY": SECRET, "CORS_ORIGINS": self.url,
            "DATABASE_URL": new_database(folder),
            "ANTHROPIC_API_KEY": "stand-in", "SIMULATOR_ENABLED": "true",
            "ANTHROPIC_BASE_URL": f"http://127.0.0.1:{ai_port}",
            "DEMO_OVERS": "1", "DEMO_INTERVAL_SECONDS": "0.5",
        }
        built = os.environ.get("E2E_SITE") or build(folder / "built")
        shutil.copytree(built, folder / "site")
        page = folder / "site" / "index.html"
        assert "Content-Security-Policy" in page.read_text(encoding="utf-8")
        for file in (page, *(folder / "site" / "assets").glob("*.js")):
            code = file.read_text(encoding="utf-8")
            assert ANY_API in code
            # The page also names the ws:// address.
            file.write_text(code.replace(
                ANY_API.split("//")[1], self.api.split("//")[1]),
                encoding="utf-8")
        subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"],
                       cwd=BACKEND, env=self.env, check=True,
                       capture_output=True)
        self.others = [
            subprocess.Popen([sys.executable, "-m", "http.server",
                              str(web_port), "--bind", "127.0.0.1",
                              "--directory", str(folder / "site")],
                             stderr=subprocess.DEVNULL),
            subprocess.Popen([sys.executable, str(
                Path(__file__).with_name("ai_stand_in.py")), str(ai_port)]),
        ]
        self.start_api()
        wait_until(lambda: answers(self.url), "the website", 40)
        self.admin_email = self.make_user("Admin One")
        subprocess.run([sys.executable, "-c", (
            "import sys; from app.database import SessionLocal; "
            "from app.models import User; db = SessionLocal(); "
            "db.query(User).filter(User.email == sys.argv[1])"
            ".update({'role': 'admin'}); db.commit()"), self.admin_email],
            cwd=BACKEND, env=self.env, check=True)
        self.admin = self.login(self.admin_email)

    def start_api(self):
        self.server = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "app.main:app", "--port",
             str(self.api_port), "--log-level", "critical"],
            cwd=BACKEND, env=self.env)
        wait_until(lambda: answers(f"{self.api}/api/health"), "the server", 40)

    def stop_api(self):
        if sys.platform == "win32":
            # A venv's python.exe starts the real one as a child.
            subprocess.run(["taskkill", "/PID", str(self.server.pid), "/T",
                            "/F"], capture_output=True)
        self.server.kill()
        self.server.wait()

    def close(self):
        self.stop_api()
        for process in self.others:
            if sys.platform == "win32":
                subprocess.run(["taskkill", "/PID", str(process.pid), "/T",
                                "/F"], capture_output=True)
            process.kill()
            process.wait()

    def call(self, method, path, token=None, **body):
        response = httpx.request(
            method, f"{self.api}/api{path}", json=body or None, timeout=20,
            headers={"Authorization": f"Bearer {token or self.admin}"})
        assert response.status_code < 300, response.text
        return response.json()

    def make_user(self, name):
        email = f"{uuid.uuid4().hex[:10]}@example.com"
        httpx.post(f"{self.api}/api/auth/signup", json={
            "name": name, "email": email, "password": PASSWORD
        }, timeout=20).raise_for_status()
        return email

    def login(self, email):
        return httpx.post(f"{self.api}/api/auth/login", json={
            "email": email, "password": PASSWORD}, timeout=20).json()["token"]


@pytest.fixture(scope="session")
def site(tmp_path_factory):
    running = Site(tmp_path_factory.mktemp("site"))
    yield running
    running.close()


@pytest.fixture(scope="session")
def browser():
    running = Browser()
    yield running
    running.close()


@pytest.fixture
def new_page(browser):
    pages = []

    def make(**size):
        pages.append(Page(browser, **size))
        return pages[-1]

    yield make
    errors = [error for page in pages for error in page.errors]
    for page in pages:
        page.close()
    assert errors == [], "the page threw an error"


class Match:
    def __init__(self, site, overs=2):
        self.site, self.id = site, f"E2E_{uuid.uuid4().hex[:8]}"
        site.call("POST", "/matches", id=self.id, team1="Chennai",
                  team2="Mumbai", overs_limit=overs)

    def ball(self, runs=0, **fields):
        return self.site.call("POST", f"/matches/{self.id}/balls", **{
            "innings": 1, "batter": "Asha Rao", "non_striker": "Bala Iyer",
            "bowler": "Kiran Das", "runs_batter": runs, **fields})

    def get(self, path):
        return self.site.call("GET", f"/matches/{self.id}/{path}")


@pytest.fixture
def match(site):
    return Match(site)


@pytest.fixture
def visit(site, new_page):
    """Open a match as a new fan, or as the admin."""
    def open_match(match_id="", name="Fan", admin=False, **size):
        page = new_page(**size)
        email = site.admin_email if admin else site.make_user(name)
        page.open(site.url)
        page.js(f"localStorage.setItem('krikbuzz_token', '{site.login(email)}')")
        page.js(f"location.hash = 'match={match_id}'")
        page.reload()
        page.sees("Live updates on")
        return page
    return open_match


SCORE = "[data-testid=score]"
SITUATION = "[data-testid=situation]"
PANEL = "[role=tabpanel]:not([hidden])"
WARNING = "dialog[open]"


# Logging in and out

def test_signup_login_and_logout(site, new_page):
    page = new_page()
    email = f"{uuid.uuid4().hex[:8]}@example.com"
    page.open(site.url)
    page.click("Create an account")
    page.fill("Name", "New Fan")
    page.fill("Email", email)
    page.fill("Password", "short")
    page.click("Create account")
    page.sees("password: String should have at least 8 characters")
    assert page.js("localStorage.length") == 0

    page.fill("Password", PASSWORD)
    page.click("Create account")
    page.sees("New Fan", ".topbar")
    page.sees("Fan", ".role-badge")
    page.sees("Live updates on")
    page.reload()
    page.sees("New Fan", ".topbar")

    page.click("Log out")
    page.sees("Log in to follow every ball live")
    assert page.js("localStorage.length") == 0

    page.fill("Email", email)
    page.fill("Password", "wrong-password")
    page.click("Log in")
    page.sees("Incorrect email or password")
    page.fill("Password", PASSWORD)
    page.click("Log in")
    page.sees("New Fan", ".topbar")


def test_an_email_can_only_be_used_once(site, new_page):
    page = new_page()
    page.open(site.url)
    page.click("Create an account")
    page.fill("Name", "Copy")
    page.fill("Email", site.admin_email)
    page.fill("Password", PASSWORD)
    page.click("Create account")
    page.sees("Email already registered")


def token_for(site, email, seconds):
    user = site.call("GET", "/auth/me", token=site.login(email))
    return jwt.encode({
        "sub": str(user["id"]),
        "exp": datetime.now(timezone.utc) + timedelta(seconds=seconds),
    }, SECRET, algorithm="HS256")


def test_expired_logins(site, new_page):
    email = site.make_user("Short Stay")
    page = new_page()
    page.open(site.url)
    for token in (token_for(site, email, -5), "nonsense"):
        page.js(f"localStorage.setItem('krikbuzz_token', '{token}')")
        page.reload()
        page.sees("Your session has ended")
        assert page.js("localStorage.length") == 0

    # One that runs out while the page is open.
    page.js("localStorage.setItem('krikbuzz_token', "
            f"'{token_for(site, email, 6)}')")
    page.reload()
    page.sees("Short Stay", ".topbar")
    page.sees("Your session has ended", seconds=10)


def test_an_unreachable_server_does_not_log_out(site, visit):
    page = visit(name="Patient")
    page.block("*/api/auth/me*")
    page.reload()
    page.sees("Cannot reach the server")
    assert page.js("localStorage.getItem('krikbuzz_token')")
    page.block()
    page.click("Try again")
    page.sees("Patient", ".topbar")


# The live match

def test_every_ball_appears_at_once(match, visit):
    page = visit(match.id)
    page.sees("The match has not started yet", SITUATION)
    page.sees("No balls have been bowled in this innings yet")

    started = time.monotonic()
    match.ball(4)
    page.sees("4/0 (0.1 ov)", SCORE)
    assert time.monotonic() - started < 2
    page.sees("Four", ".ball-list")
    # The AI line replaces the basic one, on the same ball.
    page.sees("The score is now 4/0 after 0.1 overs!", ".ball-list")
    assert page.js("document.querySelectorAll('.ball').length") == 1
    assert page.has("AI", ".ball .tag.ai")

    match.ball(extra_type="wide")
    match.ball(1)
    page.sees("6/0 (0.2 ov)", SCORE)
    match.ball(batter="Bala Iyer", non_striker="Asha Rao", is_wicket=True,
               dismissal="Caught")
    page.sees("6/1 (0.3 ov)", SCORE)
    page.sees("New batter due", ".scoreboard")
    assert page.text(".this-over").endswith("4 1wd 1 W")
    assert page.has("Wicket. Bala Iyer is out.", ".visually-hidden")


def test_scorecard_matches_the_server(site, match, visit):
    for runs in (4, 6, 1):
        match.ball(runs)
    match.ball(extra_type="leg_bye", extras=2)
    match.ball(is_wicket=True, dismissal="LBW")
    match.ball(batter="Chitra", extra_type="no_ball", runs=2)
    page = visit(match.id)
    page.click("Scorecard")

    score = match.get("score?innings=1")
    bat = match.get("batting-stats?batter=Asha Rao&innings=1")
    bowl = match.get("bowling-stats?bowler=Kiran Das&innings=1")
    page.sees(f"{score['total_runs']}/{score['wickets']} in {score['overs']} "
              f"overs · extras {score['extras']}", PANEL)
    rows = page.text(f"{PANEL} tbody tr")
    assert (f"Asha Rao lbw {bat['runs']} {bat['balls_faced']} {bat['fours']} "
            f"{bat['sixes']} {bat['strike_rate']:.2f}") in rows
    assert "Bala Iyer not out 0 0 0 0 0.00" in rows
    assert (f"Kiran Das {bowl['overs']} {bowl['runs_conceded']} "
            f"{bowl['wickets']} {bowl['wides']} {bowl['no_balls']} "
            f"{bowl['economy']:.2f}") in rows
    assert page.has(f"Run rate {score['run_rate']:.2f}", ".score-facts")


def test_the_chase_and_the_result(site, visit):
    match = Match(site, overs=1)
    page = visit(match.id)
    for _ in range(6):
        match.ball(1)
    page.sees("Mumbai need 7 runs from 6 balls", SITUATION)
    page.sees("Target 7", ".score-facts")
    page.sees("Mumbai", ".score-line h1")
    # Looking back at the first innings.
    page.click("Chennai")
    page.sees("Asha Rao", ".ball-list")
    page.click("Mumbai")

    chase = {"innings": 2, "batter": "Chitra", "non_striker": "Deepa",
             "bowler": "Esha"}
    match.ball(6, **chase)
    page.sees("Mumbai need 1 run from 5 balls", SITUATION)
    match.ball(4, **chase)
    page.sees("Mumbai won by 10 wickets", SITUATION)
    page.sees("completed", ".scoreboard .status")
    assert match.get("summary")["result"] == "Mumbai won by 10 wickets"


def test_the_demo_opens_first_and_is_replayed(visit):
    page = visit()
    assert page.has("demo", ".match-chip[aria-current]")
    page.sees("Replay", ".scoreboard-top", seconds=25)
    before = page.text(".scoreboard-top")
    # Watch it finish and start again, without a reload.
    wait_until(lambda: page.text(".scoreboard-top") != before
               and page.has("Replay", ".scoreboard-top"), "the next replay", 25)
    seqs = page.js("document.querySelectorAll('.ball').length")
    assert seqs <= 12
    page.click("Predict")
    page.sees("Leaderboard", PANEL)


def test_reconnecting_catches_up_without_repeats(site, match, visit):
    page = visit(match.id)
    match.ball(1)
    page.sees("1/0", SCORE)
    site.stop_api()
    try:
        page.sees("Connection lost. Reconnecting", ".connection")
        # Long enough for the page to be waiting between two attempts.
        time.sleep(3)
    finally:
        site.start_api()
    for _ in range(4):
        match.ball(1)
    fan = site.login(site.make_user("Meanwhile"))
    site.call("POST", f"/matches/{match.id}/chat", token=fan, text="Missed me?")
    page.sees("5/0 (0.5 ov)", SCORE, seconds=25)
    page.sees("Live updates on", ".connection")
    page.sees("Missed me?", ".chat-list")
    overs = page.text(".ball-over").split(" | ")
    assert overs == ["0.5", "0.4", "0.3", "0.2", "0.1"]
    match.ball(1)
    page.sees("6/0 (1.0 ov)", SCORE)


def test_a_match_that_cannot_be_loaded(site, match, visit):
    page = visit(match.id)
    page.block("*/summary*")
    page.reload()
    page.sees("Cannot reach the server")
    page.block()
    page.click("Try again")
    page.sees("Live updates on")


# Predictions

def test_predictions_and_the_leaderboard(match, visit):
    page = visit(match.id, name="Oracle")
    page.click("Predict")
    page.sees("Nobody has predicted yet", PANEL)
    page.fill("Over to predict", 1)
    page.pick("0-5")
    page.click("Submit prediction")
    page.sees("Saved: 0-5 runs in over 1", PANEL)
    page.sees("Over 1 Chennai 0-5 runs Submitted", ".prediction-list")
    page.sees("1. Oracle (you)", "tr.mine")
    # The same over cannot be chosen twice.
    options = "[...document.querySelectorAll('#over option')].map(o => o.value).join()"
    wait_until(lambda: page.js(options) == "2", "only over 2 to be left")

    match.ball(1)
    page.sees("Locked, being bowled", ".prediction-list")
    page.sees("are locked", PANEL)
    for _ in range(5):
        match.ball()
    page.sees("+10 points", ".prediction-list")
    page.sees("1. Oracle (you) 1 1 10", "tr.mine")

    # After a reload, everything is still there.
    page.reload()
    page.sees("Live updates on")
    page.click("Predict")
    page.sees("+10 points", ".prediction-list")
    match.ball(bowler="Other")
    page.sees("no more overs to predict", PANEL)


def test_an_over_locks_while_it_is_being_chosen(site, match, visit):
    page = visit(match.id)
    page.click("Predict")
    page.sees("Submit prediction", PANEL)
    page.fill("Over to predict", 1)
    match.ball(1)
    page.sees("Over 1 has started, so it is locked now", PANEL)
    assert page.value("Over to predict") == "2"

    # The page can be a moment behind, so the server has the last word.
    token = page.js("localStorage.getItem('krikbuzz_token')")
    site.call("POST", f"/matches/{match.id}/predictions", token=token,
              innings=1, over=2, bucket="0-5")
    page.pick("11+")
    page.click("Submit prediction")
    page.sees("You have already predicted that over", PANEL)


# Chat

def test_chat_between_two_fans(match, visit):
    asha, ravi = visit(match.id, name="Asha"), visit(match.id, name="Ravi")
    asha.sees("No messages yet")
    asha.fill("Your message", "What a match! <b>wow</b>")
    asha.click("Send")
    ravi.sees("Asha", ".chat-list")
    ravi.sees("What a match! <b>wow</b>", ".chat-list")
    asha.sees("You", ".chat-message.mine")
    assert asha.value("Your message") == ""
    assert asha.js("document.querySelectorAll('.chat-message').length") == 1

    ravi.fill("Your message", "Yes!")
    ravi.click("Send")
    asha.sees("Ravi", ".chat-list")
    asha.reload()
    asha.sees("Yes!", ".chat-list")
    assert asha.js("document.querySelectorAll('.chat-message').length") == 2


def test_chat_refusals_are_explained(match, visit):
    page = visit(match.id)
    # One caught by the word filter, one only by the AI.
    for text in ("you idiot", "something sneaky"):
        page.fill("Your message", text)
        page.click("Send")
        page.sees("Your message was blocked because it looks abusive", PANEL)
        # It stays in the box, so it can be changed.
        assert page.value("Your message") == text
    assert page.has("No messages yet", ".chat-list")

    for number in range(3):
        page.fill("Your message", f"Message {number}")
        page.click("Send")
        page.sees(f"Message {number}", ".chat-list")
    page.fill("Your message", "One too many")
    page.click("Send")
    page.sees("You can send 5 messages every 10 seconds", PANEL)
    page.sees("Wait", ".chat-form button")
    assert page.js("document.querySelector('.chat-form button').disabled")
    page.click("Send")  # waits until it is allowed again
    page.sees("One too many", ".chat-list")


# Ask the Match

def test_asking_questions(match, visit):
    match.ball(4)
    page = visit(match.id)
    page.click("Ask", "[role=tab]")
    page.fill("Your question", "What is the score?")
    page.click("Ask", ".panel-form button")
    page.sees("Looking up: What is the score?", PANEL)
    assert page.disabled("Asking…") is True
    assert page.disabled("Who is batting?") is True
    page.sees("Chennai score: 4/0 in 0.1 overs", ".answer")

    page.fill("Your question", "Who is the umpire?")
    page.click("Ask", ".panel-form button")
    page.sees("No answer in the data", ".answer.unavailable")
    page.sees("does not include that", ".answer.unavailable")

    page.block("*/ask*")
    page.fill("Your question", "Anyone there?")
    page.click("Ask", ".panel-form button")
    page.sees("Cannot reach the server", PANEL)
    assert page.value("Your question") == "Anyone there?"


# Admins

def test_admin_runs_a_simulation(site, visit):
    page = visit(admin=True)
    page.click("Manage")
    page.sees("The demo match always runs", PANEL)

    match_id = f"SIM_{uuid.uuid4().hex[:6]}"
    page.click("Create a match")
    page.fill("Match ID", match_id)
    page.fill("Team batting first", "Kochi")
    page.fill("Team batting second", "Pune")
    page.fill("Overs a side", 5)
    page.click("Create match")
    page.sees("Kochi v Pune is ready")
    page.sees(match_id, ".match-chip[aria-current]")
    page.sees("Kochi", ".score-line h1")

    # A new match opens where its line-ups are entered.
    page.sees("Not simulated yet", PANEL)
    page.sees("Bowlers: 0 of at least 5", PANEL)
    page.fill("Seconds between balls", 0.2)
    page.click("Start simulation")

    # Nothing is made up before the admin has agreed.
    page.sees("This match has no line-ups", WARNING)
    page.sees("created automatically", WARNING)
    page.sees("cannot be changed", WARNING)
    if os.environ.get("SCREENSHOTS"):
        page.screenshot(f"{os.environ['SCREENSHOTS']}/warning.png")
    page.click("Register line-ups")
    assert page.text(WARNING) == ""
    assert page.js("document.activeElement.id") == "lineup-team1-0"
    assert site.call("GET", f"/matches/{match_id}/lineups")["team1"] == []

    page.click("Start simulation")
    page.sees("This match has no line-ups", WARNING)
    page.click("Continue with placeholder players")
    page.sees("Running", PANEL)
    page.sees("Kochi Player 11", ".lineup")
    page.sees("Stop it to score by hand", PANEL)
    wait_until(lambda: page.js("document.querySelectorAll('.mark').length") > 3,
               "simulated balls")
    page.click("Stop simulation")
    page.sees("The simulation has stopped", PANEL)
    page.sees("Stopped", PANEL)
    assert site.call("GET", f"/matches/{match_id}/simulate")["status"] == "finished"
    page.sees("Record delivery", PANEL)


def fill_team(page, team, names, bowlers=range(7, 12)):
    for number, name in enumerate(names, 1):
        page.fill(f"{team} player {number}", name)
    for number in bowlers:
        label = f"Bowls: {team} player {number}"
        page.js(f"document.querySelector('[aria-label=\"{label}\"]').click()")


def test_admin_registers_line_ups(site, visit):
    page = visit(admin=True, width=360, height=740)
    match_id = f"LINE_{uuid.uuid4().hex[:6]}"
    page.click("Create a match")
    page.fill("Match ID", match_id)
    page.fill("Team batting first", "Kochi")
    page.fill("Team batting second", "Pune")
    page.click("Create match")
    page.sees("Enter its line-ups under Manage")
    page.sees("Bowlers: 0 of at least 5", PANEL)
    first = [f"Kochi Batter {chr(65 + n)}" for n in range(11)]
    second = [f"Pune Batter {chr(65 + n)}" for n in range(11)]
    saved = lambda: site.call("GET", f"/matches/{match_id}/lineups")  # noqa: E731

    # Every mistake is shown, and nothing is sent.
    fill_team(page, "Kochi", first)
    fill_team(page, "Pune", [first[0].upper(), "123", "", *second[3:]],
              bowlers=range(8, 12))
    page.click("Save line-ups")
    page.sees("5 things need to be corrected", PANEL)
    for problem in ("This name is entered twice", "A name needs letters",
                    "Enter a name", "Choose at least 5 bowlers"):
        page.sees(problem, PANEL)
    assert page.js(PROBLEMS) == []
    if os.environ.get("SCREENSHOTS"):
        page.screenshot(f"{os.environ['SCREENSHOTS']}/lineup-form.png")
    assert saved() == {"team1": [], "team2": []}

    # The names survive another tab and a turned tablet.
    page.click("Chat", "[role=tab]")
    page.click("Manage", "[role=tab]")
    page.resize(1280)
    wait_until(lambda: page.js(
        "document.querySelectorAll('[role=tablist]').length") == 2, "columns")
    page.sees("Save line-ups", PANEL)
    assert page.value("Kochi player 4") == first[3]
    fill_team(page, "Pune", second, bowlers=[7])

    page.block("*/lineups")
    page.click("Save line-ups")
    page.sees("Cannot reach the server", PANEL)
    page.block()
    page.click("Save line-ups")
    page.sees("The line-ups are saved", PANEL)
    expected = {
        f"team{team}": [{"name": name, "is_bowler": n >= 7}
                        for n, name in enumerate(names, 1)]
        for team, names in ((1, first), (2, second))}
    assert saved() == expected
    page.sees(" ".join(first[:6]), ".lineup")
    page.sees(f"{second[10]} Bowler", ".lineup")
    assert page.js(PROBLEMS) == []
    if os.environ.get("SCREENSHOTS"):
        page.screenshot(f"{os.environ['SCREENSHOTS']}/lineup-saved.png")

    # They can be corrected before the first ball, but not half-way.
    page.click("Change line-ups")
    page.fill("Kochi player 1", "Asha Rao")
    page.click("Start simulation")
    page.sees("Save or cancel your line-up changes first", PANEL)
    page.click("Cancel")
    page.sees(first[0], ".lineup")
    page.click("Change line-ups")
    page.fill("Kochi player 1", "Asha Rao")
    page.click("Save line-ups")
    page.sees("Asha Rao", ".lineup")
    expected["team1"][0]["name"] = "Asha Rao"

    # With line-ups there is no warning, and the real names play.
    page.fill("Number of balls", 2)
    page.fill("Seconds between balls", 0.2)
    page.click("Start simulation")
    page.sees("The first ball has been bowled", PANEL)
    assert page.text(WARNING) == ""
    assert not page.has("Change line-ups") and not page.has("Save line-ups")
    balls = site.call("GET", f"/matches/{match_id}/balls")["balls"]
    assert balls[0]["batter"] == "Asha Rao"
    assert saved() == expected


def test_started_matches_keep_their_players(match, visit):
    """Scored by hand without line-ups: they are neither asked for nor made."""
    match.ball(4)
    before = match.get("balls")
    page = visit(match.id, admin=True)
    page.click("Manage")
    page.sees("This match has no line-ups", PANEL)
    page.sees("The first ball has been bowled", PANEL)
    assert not page.has("Save line-ups")
    page.click("Start simulation")
    page.sees("started without line-ups", PANEL)
    assert page.text(WARNING) == ""
    assert match.get("balls") == before
    assert match.get("lineups") == {"team1": [], "team2": []}


def test_admin_scores_by_hand(match, visit):
    page = visit(match.id, admin=True)
    page.click("Manage")
    page.sees("Record delivery", PANEL)
    page.fill("Batter on strike", "Asha Rao")
    page.fill("Non-striker", "Asha Rao")
    page.fill("Bowler", "Kiran Das")
    page.pick("1")
    page.click("Record delivery")
    page.sees("The two batters must be different", PANEL)
    page.fill("Non-striker", "Bala Iyer")
    page.click("Record delivery")
    page.sees("Delivery recorded", PANEL)
    page.sees("1/0 (0.1 ov)", SCORE)
    # The batters have changed ends, and the names are ready.
    wait_until(lambda: page.value("Batter on strike") == "Bala Iyer", "strike")
    assert page.value("Bowler") == "Kiran Das"

    page.pick("Wicket")
    page.fill("How out", "Run out")
    page.fill("Who is out", "Asha Rao")
    page.click("Record delivery")
    page.sees("1/1 (0.2 ov)", SCORE)
    assert match.get("balls")["balls"][-1]["dismissed_player"] == "Asha Rao"


def test_fans_and_admins_see_different_controls(site, match, visit):
    fan, admin = visit(match.id), visit(match.id, admin=True)
    assert not fan.has("Manage") and not fan.has("Create a match")
    assert fan.has("Your message", ".chat-form")
    assert admin.has("Manage") and admin.has("Create a match")
    admin.sees("Only fans can post", PANEL)
    admin.click("Manage")
    admin.sees("Save line-ups", PANEL)
    assert not fan.has("line-ups")
    admin.click("Predict")
    admin.sees("only fans can predict", PANEL)
    # Hiding a button is not security: the server refuses fans as well.
    token = fan.js("localStorage.getItem('krikbuzz_token')")
    for method, path in (("POST", "simulate"), ("DELETE", "simulate"),
                         ("GET", "simulate"), ("POST", "balls"),
                         ("PUT", "lineups")):
        assert httpx.request(
            method, f"{site.api}/api/matches/{match.id}/{path}",
            headers={"Authorization": f"Bearer {token}"}).status_code == 403


# Layout and accessibility

PROBLEMS = """(() => {
  const seen = e => e.checkVisibility() && !e.closest('.visually-hidden');
  const name = e => (e.getAttribute('aria-label') || e.innerText ||
    [...(e.labels || [])].map(l => l.innerText).join('') || '').trim();
  const found = [];
  for (const e of document.querySelectorAll('button, input, select, a, summary'))
    if (seen(e) && !name(e)) found.push('no name: ' + e.outerHTML.slice(0, 90));
  const ids = [...document.querySelectorAll('[id]')].map(e => e.id);
  for (const id of new Set(ids))
    if (ids.filter(i => i === id).length > 1) found.push('repeated id: ' + id);
  if (document.querySelectorAll('h1').length !== 1) found.push('not one h1');

  const rgb = c => c.match(/[\\d.]+/g).map(Number);
  const light = c => { const [r, g, b] = c.slice(0, 3).map(v => (v /= 255) <= .04045
    ? v / 12.92 : ((v + .055) / 1.055) ** 2.4); return .2126*r + .7152*g + .0722*b };
  const behind = e => { for (; e; e = e.parentElement) {
    const s = getComputedStyle(e);
    // The lighter end of the only gradient, which is the harder one to read.
    if (s.backgroundImage.includes('gradient')) return [38, 62, 100];
    const c = rgb(s.backgroundColor); if (c.length < 4 || c[3] === 1) return c;
  } return [255, 255, 255] };
  const walk = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  while (walk.nextNode()) {
    const e = walk.currentNode.parentElement;
    if (!walk.currentNode.data.trim() || !seen(e) || e.closest('.skip-link')
        || e.closest(':disabled')) continue;
    const s = getComputedStyle(e), a = light(rgb(s.color)), b = light(behind(e));
    const ratio = (Math.max(a, b) + .05) / (Math.min(a, b) + .05);
    const big = parseFloat(s.fontSize) >= 24 ||
      (parseFloat(s.fontSize) >= 18.66 && +s.fontWeight >= 700);
    if (ratio < (big ? 3 : 4.5))
      found.push(`contrast ${ratio.toFixed(1)}: ` + walk.currentNode.data.slice(0, 40));
  }
  const wide = document.documentElement.scrollWidth - innerWidth;
  if (wide > 0) found.push(`${wide}px too wide`);
  return [...new Set(found)];
})()"""


def check(page, tabs):
    for tab in tabs:
        page.click(tab, "[role=tab]")
        assert page.js(PROBLEMS) == [], tab


@pytest.mark.parametrize("width, height", [(320, 640), (768, 1024), (1280, 900)])
def test_layout_and_accessibility(site, visit, width, height):
    match = Match(site)
    for runs in (4, 1, 0, 6):
        match.ball(runs, commentary="A" * 60 if runs == 6 else None)
    match.ball(is_wicket=True, dismissal="Caught and bowled",
               batter="Bala Iyer", non_striker="Asha Rao")
    page = visit(match.id, admin=True, width=width, height=height)
    tabs = ["Scorecard", "Manage", "Ball by ball", "Chat", "Predict", "Ask"]
    check(page, tabs)
    folder = os.environ.get("SCREENSHOTS")
    if folder:
        fan = visit(match.id, name="Meena", width=width, height=height)
        fan.fill("Your message", "Great shot!") if width >= 1000 else None
        fan.screenshot(f"{folder}/fan-{width}.png")
    # Phones have one row of tabs, and wide screens have two.
    assert page.js("document.querySelectorAll('[role=tablist]').length") == (
        2 if width >= 1000 else 1)


def test_login_page_accessibility(site, new_page):
    page = new_page(width=320, height=640)
    page.open(site.url)
    page.sees("Krikbuzz Live")
    assert page.js(PROBLEMS) == []
    page.click("Create an account")
    assert page.js(PROBLEMS) == []


def test_keyboard_only(match, visit):
    page = visit(match.id, width=400)
    page.js("document.querySelector('[role=tab]').focus()")
    selected = "document.activeElement.innerText.trim()"
    for key, code, expected in (
        ("ArrowRight", 39, "Scorecard"), ("End", 35, "Ask"),
        ("ArrowRight", 39, "Ball by ball"), ("ArrowLeft", 37, "Ask"),
        ("Home", 36, "Ball by ball"), ("ArrowRight", 39, "Scorecard"),
        ("ArrowRight", 39, "Chat"),
    ):
        page.press(key, code)
        assert page.js(selected) == expected
        assert page.js("document.activeElement.getAttribute('aria-selected')"
                       ) == "true"
    # A chat message can be sent with Enter, and keeps through a tab change.
    page.fill("Your message", "Half a thought")
    page.click("Ask", "[role=tab]")
    page.click("Chat", "[role=tab]")
    assert page.value("Your message") == "Half a thought"
    page.js("document.querySelector('#chat-text').focus()")
    page.press("Enter", 13)
    page.sees("Half a thought", ".chat-list")
