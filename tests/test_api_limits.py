"""Part 15 (S9): size limits are checked before anything is parsed or run."""

import pytest

from app import config
from app.api.main import app
from tests.asgi import request

POST = "/api/no-such-endpoint"  # past the guard, the app answers 405 and touches nothing
BIG = b'{"text": "' + b"x" * (config.MAX_BODY_BYTES + 1) + b'"}'


def test_body_over_the_limit_by_content_length_gets_413():
    status, _, body = request(app, "POST", POST, body=BIG,
                              headers={"Content-Type": "application/json"})
    assert status == 413
    assert b"too large" in body


def test_chunked_body_without_length_growing_past_the_limit_gets_413():
    status, _, _ = request(app, "POST", "/api/chat", body=BIG, chunks=8, content_length=False,
                           headers={"Content-Type": "application/json"})
    assert status == 413


def test_lying_content_length_does_not_get_past_the_limit():
    status, _, _ = request(app, "POST", "/api/chat", body=BIG, chunks=8,
                           headers={"Content-Type": "application/json", "Content-Length": "10"})
    assert status == 413


def test_non_numeric_content_length_gets_413():
    status, _, _ = request(app, "POST", POST, body=b"{}",
                           headers={"Content-Type": "application/json", "Content-Length": "abc"})
    assert status == 413


def test_body_at_the_limit_passes():
    status, _, _ = request(app, "POST", POST, body=b" " * config.MAX_BODY_BYTES,
                           headers={"Content-Type": "application/json"})
    assert status == 405


def test_chat_message_too_long_is_refused_before_the_agent_runs(monkeypatch):
    import app.api.main as main
    monkeypatch.setattr(main, "get_session", lambda: pytest.fail("the agent must not run"))
    status, _, body = request(app, "POST", "/api/chat",
                              json={"text": "x" * (config.MAX_MESSAGE_CHARS + 1)})
    assert status == 422
    assert b"text" in body and b"Traceback" not in body


def test_refine_instruction_too_long_is_refused(monkeypatch):
    import app.api.main as main
    monkeypatch.setattr(main, "get_session", lambda: pytest.fail("the agent must not run"))
    status, _, _ = request(app, "POST", "/api/runs/1/refine",
                           json={"ids": [1], "instruction": "x" * (config.MAX_INSTRUCTION_CHARS + 1)})
    assert status == 422


@pytest.mark.parametrize("limit", [0, -1, config.RUNS_LIMIT_MAX + 1, 10**9])
def test_runs_limit_out_of_range_is_refused(monkeypatch, limit):
    import app.api.main as main
    monkeypatch.setattr(main, "reading", lambda: pytest.fail("the store must not be read"))
    status, _, _ = request(app, "GET", f"/api/runs?limit={limit}")
    assert status == 422
