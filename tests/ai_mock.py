"""Stands in for the AI service. The real SDK runs, but `reply` answers it."""
import asyncio
import json

import httpx2
from anthropic import AsyncAnthropic, DefaultAsyncHttpxClient


def said(text, stop_reason="end_turn"):
    if not isinstance(text, str):
        text = json.dumps(text)
    return httpx2.Response(200, json={
        "id": "msg_test", "type": "message", "role": "assistant",
        "model": "claude-haiku-5-5", "stop_reason": stop_reason,
        "stop_sequence": None, "content": [{"type": "text", "text": text}],
        "usage": {"input_tokens": 1, "output_tokens": 1}})


def error(status, **headers):
    return httpx2.Response(status, headers=headers, json={
        "type": "error", "error": {"type": "api_error", "message": "no"}})


async def hang(_=None):
    await asyncio.sleep(30)


# How each kind of failure is described in the log.
FAILURES = [
    (lambda _: error(401), "API key was rejected"),
    (lambda _: error(429), "rate limited"),
    (lambda _: error(529), "HTTP 529"),
    (lambda _: httpx2.ConnectError("down"), "could not connect"),
    (hang, "timed out"),
    (lambda _: said("Half an", stop_reason="max_tokens"), "no answer|could not"),
    (lambda _: said("I won't", stop_reason="refusal"), "no answer|could not"),
]


def mock_client(reply, requests):
    """`reply` is called with the body of each request."""
    async def handle(request):
        body = json.loads(request.content)
        requests.append(body)
        result = reply(body)
        if asyncio.iscoroutine(result):
            result = await result
        if isinstance(result, Exception):
            raise result
        return result

    return AsyncAnthropic(
        api_key="test-key-value", max_retries=0,
        http_client=DefaultAsyncHttpxClient(
            transport=httpx2.MockTransport(handle)))
