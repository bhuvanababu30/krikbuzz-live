"""The one place that talks to Claude for commentary and Ask the Match.

Callers must always have an answer of their own ready: `AIUnavailable` is
raised whenever Claude cannot give a usable one in time.
"""
import asyncio
import logging
import time
from contextlib import contextmanager
from typing import Optional

import anthropic
from pydantic import ValidationError

from app.config import settings

logger = logging.getLogger(__name__)

# After several failures in a row, stop asking for a while. Otherwise every
# request would wait for the full timeout during an outage.
FAILURES_BEFORE_PAUSE = 3
PAUSE_SECONDS = 30
LONGEST_PAUSE_SECONDS = 300


class AIUnavailable(Exception):
    """Claude gave no usable answer. The message says why.

    `outage` means the service itself failed, not just this one answer.
    """

    def __init__(self, reason: str, outage: bool = False,
                 pause_seconds: float = 0):
        super().__init__(reason)
        self.outage = outage
        self.pause_seconds = pause_seconds


def _asked_to_wait(error: anthropic.APIStatusError) -> float:
    try:
        seconds = float(error.response.headers.get("retry-after", ""))
    except ValueError:
        return PAUSE_SECONDS
    return min(max(seconds, 1), LONGEST_PAUSE_SECONDS)


@contextmanager
def ai_errors():
    """Turn every way a request can fail into AIUnavailable."""
    try:
        yield
    except anthropic.AuthenticationError:
        raise AIUnavailable("the API key was rejected", outage=True)
    except anthropic.RateLimitError as error:
        raise AIUnavailable("rate limited by the AI service", outage=True,
                            pause_seconds=_asked_to_wait(error))
    except anthropic.APIStatusError as error:
        raise AIUnavailable(f"HTTP {error.status_code}", outage=True)
    except (anthropic.APITimeoutError, asyncio.TimeoutError):
        raise AIUnavailable("timed out", outage=True)
    except anthropic.APIConnectionError:
        raise AIUnavailable("could not connect", outage=True)
    except (ValidationError, ValueError):
        raise AIUnavailable("the answer could not be read")


def new_client(timeout: float) -> anthropic.AsyncAnthropic:
    return anthropic.AsyncAnthropic(
        api_key=settings.ai_api_key,
        timeout=timeout,
        # Someone is waiting, so fall back instead of trying again.
        max_retries=0,
    )


class AIService:
    def __init__(self, client: Optional[anthropic.AsyncAnthropic] = None):
        self._client = client
        self._failures = 0
        self._paused_until = 0.0

    @property
    def configured(self) -> bool:
        return self._client is not None

    @property
    def available(self) -> bool:
        return self.configured and time.monotonic() >= self._paused_until

    def start(self) -> None:
        if settings.ai_api_key is None:
            logger.warning(
                "AI commentary and AI answers are off because "
                "ANTHROPIC_API_KEY is not set. Built-in ones are in use.")
            return
        self._client = new_client(settings.ai_ask_timeout_seconds)

    async def stop(self) -> None:
        if self._client is not None:
            await self._client.close()
            self._client = None

    async def ask(self, timeout: float, system: str, content: str,
                  answer_type=None):
        """The text of Claude's answer, or an `answer_type` if one is given."""
        if not self.available:
            raise AIUnavailable("paused after earlier failures")
        request = {
            "model": settings.ai_model,
            # Room for a little thinking as well as the short answer.
            "max_tokens": 1024,
            "output_config": {"effort": "low"},
            "system": system,
            "messages": [{"role": "user", "content": content}],
        }
        try:
            with ai_errors():
                if answer_type is None:
                    call = self._client.messages.create(**request)
                else:
                    call = self._client.messages.parse(
                        **request, output_format=answer_type)
                response = await asyncio.wait_for(call, timeout)
        except AIUnavailable as error:
            self._note_failure(error)
            raise

        if self._failures:
            logger.warning("The AI service is working again")
            self._failures = 0

        if answer_type is None:
            answer = "".join(
                part.text for part in response.content if part.type == "text"
            ).strip()
        else:
            answer = response.parsed_output
        if response.stop_reason != "end_turn" or not answer:
            raise AIUnavailable(f"no answer: {response.stop_reason}")
        return answer

    def _note_failure(self, error: AIUnavailable) -> None:
        if not error.outage:
            return
        self._failures += 1
        pause = error.pause_seconds
        if self._failures >= FAILURES_BEFORE_PAUSE:
            pause = max(pause, PAUSE_SECONDS)
        # Requests already waiting may fail after the pause has begun.
        if pause and time.monotonic() >= self._paused_until:
            self._paused_until = time.monotonic() + pause
            logger.warning(
                "The AI service is paused for %.0f seconds (%s). Built-in "
                "commentary and answers are in use.", pause, error)


ai = AIService()
