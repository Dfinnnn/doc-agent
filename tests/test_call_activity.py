"""Part 23 Done-when: every model call of a sync shows in Activity with its tokens.
Fakes only: a fake model, a fake Sheet and logbook, a temp database."""

import json
from contextlib import contextmanager
from datetime import date, timedelta

from app.api import main
from app.llm.gateway import Gateway
from app.store.db import Store
from app.tools import sync as sync_tool
from app.tools.proposals import set_context


class SyncModel:
    """Answers each sync batch like the model would, with its own token counts."""

    def __init__(self):
        self.batches = 0

    def chat_json(self, system, user):
        self.batches += 1
        days = json.loads(user)["days"]
        reply = {"days": [{"date": d["date"], "activities": [d["tasks"]]} for d in days]}
        return reply, {"input": 100 * self.batches, "output": 10 * self.batches}


def test_every_call_of_a_sync_shows_in_activity_with_its_tokens(tmp_path, monkeypatch):
    first = date(2026, 11, 2)  # a Monday
    days = [first + timedelta(days=n) for n in range(14) if (first + timedelta(days=n)).weekday() < 5]
    sheet = [{"date": d, "mode": "WFO", "tasks": f"Task on {d:%d/%m}"} for d in days]  # 10 days
    monkeypatch.setattr(sync_tool, "FIRST_DAY", first)
    monkeypatch.setattr(sync_tool.logbook_docx, "read_logbook", lambda: [])
    monkeypatch.setattr(sync_tool.logbook_docx, "week_of", lambda day: 1)
    monkeypatch.setattr(sync_tool.sheets, "read_month", lambda year, month: sheet)
    monkeypatch.setattr(sync_tool, "propose_week_tables", lambda week: [])
    monkeypatch.setattr(sync_tool, "save_proposal", lambda kind, target, proposal, issues: 1)

    store = Store(tmp_path / "agent.db")
    run_id = store.start_run("sync", "fake", "fake-model")
    model = SyncModel()
    set_context(store, run_id, Gateway(model, "fake-model", store, run_id))
    result = sync_tool.sync("02/11/2026", "13/11/2026")
    assert result["logbook_entries"] == 10 and model.batches == 2  # 8 + 2 days

    @contextmanager
    def reading():
        yield store
    monkeypatch.setattr(main, "reading", reading)
    calls = main.run_events(run_id)["llm_calls"]
    assert [(c["step"], c["tokens_in"], c["tokens_out"], c["outcome"]) for c in calls] == [
        ("draft_sync", 100, 10, "ok"), ("draft_sync", 200, 20, "ok")]
