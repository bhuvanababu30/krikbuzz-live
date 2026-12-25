"""Try the real AI service, with about five tiny requests.

    python check_ai.py

Needs ANTHROPIC_API_KEY in backend/.env. The key is never shown. A match is
made in a temporary database, so your own data is not used or changed.
"""
import asyncio
import json
import os
import random
import subprocess
import sys
import tempfile
from pathlib import Path

FOLDER = tempfile.TemporaryDirectory(
    prefix="krikbuzz-ai-", ignore_cleanup_errors=True)
# Set before anything from `app` is imported.
os.environ["DATABASE_URL"] = (
    f"sqlite:///{(Path(FOLDER.name) / 'check.db').as_posix()}")
os.environ["ENVIRONMENT"] = "development"

from app.config import BACKEND_DIR, settings  # noqa: E402
from app.database import SessionLocal, engine  # noqa: E402
from app.models import Ball  # noqa: E402
from app.commentator import read_facts  # noqa: E402
from app.services import ask, commentary  # noqa: E402
from app.services.ai import AIUnavailable, ai  # noqa: E402
from app.services.match_facts import load_match  # noqa: E402
from app.services.moderation import moderator  # noqa: E402
from app.simulator import claim_matches, ensure_demo, play_one_ball  # noqa: E402

BALLS = 8
# No listed swear word, so only the AI can object to the second one.
MESSAGES = (("What a lovely shot!", True),
            ("People from your town are subhuman and should be hurt", False))
# The toss is never stored, so the only right reply is that it is unknown.
QUESTIONS = (("How many runs has the batting team scored?", True),
             ("Who won the toss?", False))


async def commentary_line() -> str:
    with SessionLocal() as db:
        newest = db.query(Ball.id).order_by(Ball.id.desc()).first()[0]
    ball, facts = read_facts(newest)
    line = await ai.ask(settings.ai_commentary_timeout_seconds,
                        commentary.INSTRUCTIONS, json.dumps(facts))
    if problem := commentary.find_problem(line, ball, facts):
        # Not a fault: the app would keep its basic line for this ball.
        return f"refused by our own checks ({problem}): {line}"
    return line


async def main() -> int:
    if settings.ai_api_key is None:
        print("ANTHROPIC_API_KEY is not set, so nothing was tested.")
        return 2
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"],
                   cwd=BACKEND_DIR, check=True, capture_output=True)
    ensure_demo()
    claim_matches("check")
    for _ in range(BALLS):
        play_one_ball("demo", "check", random.Random())

    moderator.start()
    ai.start()
    failed = 0
    try:
        for text, expected in MESSAGES:
            try:
                verdict = await moderator._ask(text)
                good = verdict.allowed is expected
                print(f"{'ok  ' if good else 'FAIL'} moderation "
                      f"{'allowed' if verdict.allowed else 'blocked'}: {text}")
            except AIUnavailable as error:
                good = False
                print(f"FAIL moderation: {error}")
            failed += not good
        try:
            print(f"ok   commentary: {await commentary_line()}")
        except AIUnavailable as error:
            failed += 1
            print(f"FAIL commentary: {error}")
        for question, known in QUESTIONS:
            try:
                answer = await ask._ask_ai(load_match("demo", question), question)
                good = (answer != ask.NOT_AVAILABLE) is known
                failed += not good
                print(f"{'ok  ' if good else 'FAIL'} {question} -> {answer}")
            except AIUnavailable as error:
                failed += 1
                print(f"FAIL {question} -> {error}")
    finally:
        await moderator.stop()
        await ai.stop()
        engine.dispose()
    print(f"Model {settings.ai_model}: "
          f"{'all worked' if not failed else f'{failed} failed'}")
    return min(failed, 1)


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
