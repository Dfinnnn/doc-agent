"""A10 (Part 24): search and summary read the app's records instead of every month tab.
Only when the period has no records at all do they read the tabs, and they say which
source they used; the two are never mixed. Fake records, fake tabs, fake model."""

from datetime import date

import pytest

from app.store import records
from app.store.db import Store
from app.tools import day_source, proposals, reads, summarize

DAY = date(2026, 10, 5)


def sheet_row(day, task):
    return {"date": day, "clock_in": "09:00", "clock_out": "18:00", "break_time": "01:00",
            "mode": "WFO", "tasks": task, "challenges": "", "learnings": "Joins", "next_steps": ""}


def record_fields(task):
    return {"mode": "WFO", "clock_in": "09:00", "clock_out": "18:00", "break_time": "01:00",
            "tasks": [{"text": line, "origin": "notes"} for line in task.splitlines()],
            "challenges": [], "learnings": [{"text": "Joins", "origin": "notes"}],
            "next_steps": []}


class FakeGateway:
    def __init__(self):
        self.sent = None

    def chat_tools(self, messages, tools, step):
        self.sent = messages[1]["content"]
        return {"content": "Built the Acme export (05/10)."}


@pytest.fixture
def store(tmp_path):
    store = Store(tmp_path / "agent.db")
    proposals.set_context(store, store.start_run("read", "test", "fake"), FakeGateway())
    yield store
    proposals.set_context(None, None)


def tabs(monkeypatch, rows):
    calls = []

    def read_month(year, month):
        calls.append((year, month))
        return [r for r in rows if (r["date"].year, r["date"].month) == (year, month)]
    monkeypatch.setattr(day_source.sheets, "read_month", read_month)
    return calls


def test_search_reads_records_not_tabs(store, monkeypatch):
    records.save_version(store.conn, DAY.isoformat(), record_fields("Built the Acme export"), "import")
    calls = tabs(monkeypatch, [])
    result = reads.search_records("acme")
    assert calls == [] and result["source"] == day_source.RECORDS_SOURCE
    assert result["total"] == 1 and result["matches"][0]["tasks"] == "Built the Acme export"


def test_search_falls_back_to_tabs_only_with_no_records_and_says_so(store, monkeypatch):
    calls = tabs(monkeypatch, [sheet_row(DAY, "Built the Acme export")])
    result = reads.search_records("acme")
    assert calls and result["source"] == day_source.TABS_SOURCE and result["total"] == 1


def test_the_same_days_give_the_same_matches_from_either_source(store, monkeypatch):
    rows = [sheet_row(DAY, "Built the Acme export\nFixed a bug"),
            sheet_row(date(2026, 10, 6), "Reviewed Acme tests")]
    tabs(monkeypatch, rows)
    from_tabs = reads.search_records("acme")
    for row in rows:
        records.save_version(store.conn, row["date"].isoformat(), record_fields(row["tasks"]),
                             "import")
    from_records = reads.search_records("acme")
    assert from_records["matches"] == from_tabs["matches"] and from_records["total"] == 2


def test_sources_are_never_mixed(store, monkeypatch):
    # A record for one day of October: the other days' tabs are not read to fill in
    records.save_version(store.conn, DAY.isoformat(), record_fields("Built the Acme export"), "import")
    calls = tabs(monkeypatch, [sheet_row(date(2026, 10, 9), "Tab-only Acme day")])
    result = summarize.summarize("month", month=10, year=2026)
    assert calls == [] and result["days_used"] == 1
    assert result["source"] == day_source.RECORDS_SOURCE


def test_summary_sends_only_the_periods_records(store, monkeypatch):
    records.save_version(store.conn, DAY.isoformat(), record_fields("Built the Acme export"), "import")
    records.save_version(store.conn, "2026-11-02", record_fields("November work"), "import")
    tabs(monkeypatch, [])
    result = summarize.summarize("month", month=10, year=2026)
    sent = proposals.CONTEXT["llm"].sent
    assert "05/10" in sent and "November work" not in sent
    assert result["summary"] == "Built the Acme export (05/10)."


def test_the_summary_fallback_still_works_and_says_so(store, monkeypatch):
    tabs(monkeypatch, [sheet_row(DAY, "Built the Acme export")])
    result = summarize.summarize("range", date_from="01/10/2026", date_to="31/10/2026")
    assert result["days_used"] == 1 and result["source"] == day_source.TABS_SOURCE
