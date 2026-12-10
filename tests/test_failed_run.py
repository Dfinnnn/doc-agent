"""Part 17 (rest of P1e): a run that ends in an error is shown as failed, with
the plain reason and how many changes it saved; those stay reviewable."""

import json

import openai

from app.agent import loop
from app.store.db import Store
from tests.asgi import request


class Session:
    """A real store; a model that saves two proposals through a tool, then fails."""
    def __init__(self, store):
        self.store = store
        self.messages = []
        self.tools = []
        self.llm = self

    def for_run(self, store, run_id):
        return self

    def recorder(self, run_id):
        return lambda kind, data: self.store.log(run_id, kind, data)


def failing_ask(store):
    def ask(llm, messages, tools, record, show=None):
        run_id = store.last_run_id()
        for day in ("09/11/2026", "10/11/2026"):
            store.add_operation(run_id, "sheet_row", day, {"date": day, "tasks": "x"}, [])
        raise openai.APITimeoutError(request=None)
    return ask


def test_failed_run_shows_its_reason_and_saved_count(tmp_path, monkeypatch):
    store = Store(tmp_path / "agent.db")
    monkeypatch.setattr(loop, "ask", failing_ask(store))
    monkeypatch.setattr(loop, "set_context", lambda *a: None)
    reply = loop.handle_message(Session(store), "log update: fixed login")
    assert reply["kind"] == "error"
    run = store.recent_runs(1)[0]
    assert run["failed"] == "The model took too long to answer. Try again in a moment."
    assert run["saved"] == 2
    assert run["statuses"] == {"proposed": 2}   # still waiting for review


def test_a_run_that_did_not_fail_has_no_failed_reason(tmp_path):
    store = Store(tmp_path / "agent.db")
    run_id = store.start_run("hi", "fake", "fake")
    store.log(run_id, "error", {"operation": 3, "error": "refine of #3 failed"})  # one change, not the run
    assert store.recent_runs(1)[0]["failed"] is None


def test_chat_reply_for_a_failed_run(tmp_path, monkeypatch):
    import app.api.main as main
    store = Store(tmp_path / "agent.db")
    session = Session(store)
    monkeypatch.setattr(loop, "ask", failing_ask(store))
    monkeypatch.setattr(loop, "set_context", lambda *a: None)
    monkeypatch.setattr(main, "get_session", lambda: session)
    monkeypatch.setattr(main, "proposals", lambda s, run_id: [{"id": op["id"]} for op in s.operations(run_id)])
    status, _, body = request(main.app, "POST", "/api/chat", json={"text": "log update"})
    reply = json.loads(body)
    assert status == 200 and reply["kind"] == "error"
    assert reply["failed"].startswith("The model took too long")
    assert reply["saved"] == 2 and len(reply["proposals"]) == 2
