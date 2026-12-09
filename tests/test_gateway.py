"""Part 23: the gateway logs every model call, safely. A fake adapter: no provider is called."""

import sqlite3

import pytest

from app.llm.gateway import Gateway
from app.store import migrations
from app.store.db import Store
from app.store.records import DEFAULT_WORKSPACE


class FakeAdapter:
    def __init__(self, tokens={"input": 120, "output": 30}, fails=None):
        self.tokens, self.fails = tokens, fails

    def chat_json(self, system, user):
        if self.fails:
            raise self.fails
        return {"ok": True}, self.tokens

    def chat_tools(self, messages, tools):
        if self.fails:
            raise self.fails
        return {"content": "hi", "tool_calls": [], "tokens": self.tokens, "message": {}}


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path / "agent.db")


def gateway(store, **adapter):
    run_id = store.start_run("test", "fake", "fake-model")
    return Gateway(FakeAdapter(**adapter), "fake-model", store, run_id), run_id


def test_each_call_is_logged_with_tokens_and_time(store):
    gw, run_id = gateway(store)
    assert gw.chat_json("sys", "user", step="draft_log_update") == {"ok": True}
    assert gw.chat_tools([], None, step="agent")["content"] == "hi"
    calls = store.llm_calls(run_id)
    assert [(c["kind"], c["step"], c["tokens_in"], c["tokens_out"], c["outcome"]) for c in calls] == [
        ("json", "draft_log_update", 120, 30, "ok"), ("tools", "agent", 120, 30, "ok")]
    assert all(c["ms"] >= 0 and c["model"] == "fake-model" for c in calls)
    assert all(c["workspace"] == DEFAULT_WORKSPACE for c in calls)


def test_the_log_holds_no_prompt_reply_or_key(store):
    columns = [row[1] for row in store.conn.execute("PRAGMA table_info(llm_calls)")]
    assert columns == ["id", "run_id", "workspace", "at", "model", "kind", "step",
                       "tokens_in", "tokens_out", "ms", "outcome", "error"]


def test_tokens_stay_empty_when_the_provider_sends_none(store):
    gw, run_id = gateway(store, tokens=None)
    gw.chat_json("sys", "user", step="draft_entry")
    call = store.llm_calls(run_id)[0]
    assert call["tokens_in"] is None and call["tokens_out"] is None


def test_a_model_error_is_logged_then_raised_unchanged(store):
    error = RuntimeError("x" * 1000)
    gw, run_id = gateway(store, fails=error)
    with pytest.raises(RuntimeError) as raised:
        gw.chat_json("sys", "user", step="draft_sync")
    assert raised.value is error
    call = store.llm_calls(run_id)[0]
    assert call["outcome"] == "error" and call["tokens_in"] is None
    assert call["error"].startswith("RuntimeError: xxx") and len(call["error"]) == 300


def test_a_log_that_cannot_be_written_never_breaks_the_answer(store, capsys):
    gw, run_id = gateway(store)
    store.conn.execute("DROP TABLE llm_calls")
    assert gw.chat_json("sys", "user", step="refine") == {"ok": True}
    assert gw.chat_tools([], None, step="agent")["content"] == "hi"
    warnings = capsys.readouterr().err
    assert warnings.count("model call log could not be written") == 1  # once, not every call


def test_a_step_not_in_the_code_list_is_refused(store):
    gw, _ = gateway(store)
    with pytest.raises(ValueError, match="unknown model call step"):
        gw.chat_json("sys", "user", step="anything the model said")


def test_without_a_store_nothing_is_logged(store):
    assert Gateway(FakeAdapter(), "m").chat_json("s", "u", step="connection_check") == {"ok": True}


def test_a_v3_database_upgrades_to_the_call_log(tmp_path, monkeypatch):
    real = migrations.load_migrations
    monkeypatch.setattr(migrations, "load_migrations", lambda: real()[:3])
    path = tmp_path / "agent.db"
    old = Store(path)
    run_id = old.start_run("before", "p", "m")
    old.conn.close()
    monkeypatch.setattr(migrations, "load_migrations", real)
    new = Store(path)
    assert new.backup is not None  # copied first
    assert new.conn.execute("PRAGMA user_version").fetchone()[0] == len(real())
    assert new.llm_calls(run_id) == []
    names = {r[0] for r in new.conn.execute("SELECT name FROM sqlite_master WHERE type='index'")}
    assert "llm_calls_by_run" in names
