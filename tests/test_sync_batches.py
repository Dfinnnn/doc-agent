"""Part 17 (A4): one failed sync batch loses only its own days. The other batches'
proposals are saved, the failed days are listed with the plain reason, and the
gateway still logs the failed model call. A real store and gateway; a fake model."""

import json
from datetime import date, timedelta

import openai
import pytest

from app.llm.gateway import Gateway
from app.store.db import Store
from app.tools import proposals, sync


class Model:
    """Answers every batch except the second, which times out."""
    def __init__(self):
        self.calls = 0

    def chat_json(self, system, user):
        self.calls += 1
        if self.calls == 2:
            raise openai.APITimeoutError(request=None)
        days = json.loads(user)["days"]
        return {"days": [{"date": d["date"], "activities": [d["tasks"]]} for d in days]}, None


def test_the_middle_batch_fails_and_the_others_are_still_proposed(tmp_path, monkeypatch):
    store = Store(tmp_path / "agent.db")
    run_id = store.start_run("sync", "fake", "fake-model")
    gateway = Gateway(Model(), "fake-model", store, run_id)
    monkeypatch.setattr(proposals, "CONTEXT", {"store": store, "run_id": run_id, "llm": gateway})
    monkeypatch.setattr(proposals, "logbook_order_problems", lambda: [])
    monkeypatch.setattr(sync, "propose_week_tables", lambda week: [])
    monkeypatch.setattr(sync, "check_draft_against_notes", lambda notes, draft: [])
    monkeypatch.setattr(sync.logbook_docx, "read_logbook", lambda *a: [])

    # 24 weekdays from Monday 07/09/2026: three batches of 8
    days, day = [], date(2026, 9, 7)
    while len(days) < 3 * sync.SYNC_BATCH:
        if day.weekday() < 5:
            days.append(day)
        day += timedelta(days=1)
    monkeypatch.setattr(sync.sheets, "read_month", lambda y, m: [
        {"date": d, "mode": "WFO", "tasks": f"Task of {d:%d/%m}"} for d in days if d.month == m])

    result = sync.sync(f"{days[0]:%d/%m/%Y}", f"{days[-1]:%d/%m/%Y}")

    proposed = {op["target"] for op in store.operations(run_id) if op["kind"] == "logbook_entry"}
    first, middle, last = days[:8], days[8:16], days[16:]
    assert proposed == {f"{d:%d/%m/%Y}" for d in first + last}
    assert result["logbook_entries"] == 16
    failed_line = [s for s in result["skipped"] if "model call failed" in s]
    assert len(failed_line) == 1
    assert all(f"{d:%d/%m/%Y}" in failed_line[0] for d in middle)
    assert "took too long" in failed_line[0] and "sync these days again" in failed_line[0]
    outcomes = [c["outcome"] for c in store.llm_calls(run_id)]
    assert outcomes == ["ok", "error", "ok"]
