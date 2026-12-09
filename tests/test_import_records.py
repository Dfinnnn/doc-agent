"""Part 22: the one-time import of past Sheet days as records.
The Sheet is a fake: nothing here reads or writes Google or a logbook file."""

from datetime import date

import pytest

from app.agent.approval import decision, undo
from app.agent.approval.decision import decide
from app.agent.approval.preview import describe, preview_data
from app.store import records
from app.store.db import Store
from app.tools import import_records as tool
from app.tools.proposals import set_context
from app.tools.registry import TOOLS

FIRST = {"mode": "WFO", "clock_in": "09:00:00", "clock_out": "18:00:00", "break_time": "01:00:00",
         "tasks": "Set up the laptop\nRead the handbook", "challenges": "", "learnings": "",
         "next_steps": "", "hours": "8:00:00", "supervisor_comment": ""}


def sheet_rows():
    return {
        (2026, 11): [
            {**FIRST, "date": "02/11/2026", "row": 2},
            {**FIRST, "date": "", "row": 3},                     # no date
            {**FIRST, "date": "3rd Nov", "row": 4},              # not dd/mm/yyyy
            {**{k: "" for k in FIRST}, "date": "04/11/2026", "row": 5},  # empty day
            {**FIRST, "date": "05/11/2026", "row": 6, "mode": "Holiday"},  # bad mode
        ],
    }


@pytest.fixture
def store(tmp_path, monkeypatch):
    rows = sheet_rows()
    reads = []

    def read_month_rows(year, month):
        reads.append((year, month))
        if (year, month) not in rows:
            raise ValueError(f"no tab for {month}/{year}")
        return [dict(r) for r in rows[(year, month)]]
    monkeypatch.setattr(tool.sheets, "read_month_rows", read_month_rows)
    monkeypatch.setitem(tool.config.WORKSHEET, "first_day", "2026-10-01")

    class Today(date):
        @classmethod
        def today(cls):
            return date(2026, 11, 30)
    monkeypatch.setattr(tool, "date", Today)
    monkeypatch.setattr(decision.logbook_docx, "check_writable", lambda: None)
    monkeypatch.setattr(decision, "check_logbook_plan", lambda approved: None)
    store = Store(tmp_path / "agent.db")
    store.reads = reads
    return store


def run_import(store):
    run_id = store.start_run("import", "fake", "fake")
    set_context(store, run_id)
    return run_id, tool.import_records()


def test_the_tool_only_proposes(store):
    assert TOOLS["import_records"]["access"] == "propose"
    run_id, result = run_import(store)
    assert result["days"] == 2 and result["empty_days"] == 1
    assert store.reads == [(2026, 10), (2026, 11)]  # each month read once
    assert records.current(store.conn, "2026-11-02") is None  # nothing saved before approval


def test_bad_dates_are_listed_as_skipped_never_guessed(store):
    run_id, result = run_import(store)
    assert {"where": "November2026 row 3", "reason": "no date"} in result["skipped"]
    assert {"where": "November2026 row 4",
            "reason": "date cell '3rd Nov' is not dd/mm/yyyy"} in result["skipped"]
    assert any(s["where"] == "October2026" for s in result["skipped"])  # unreadable tab, said so
    assert [op["target"] for op in store.operations(run_id)] == ["02/11/2026", "05/11/2026"]


def test_the_preview_shows_each_day(store):
    run_id, result = run_import(store)
    op = store.operations(run_id)[0]
    data = preview_data(op)
    assert data["note"] == "from November2026 row 2"
    assert {"name": "tasks", "old": "", "new": "Set up the laptop\nRead the handbook"} in data["fields"]
    assert "new record, from November2026 row 2" in describe(op)


def test_approval_saves_exactly_the_previewed_values_as_imported(store):
    run_id, result = run_import(store)
    good, bad_mode = store.operations(run_id)
    results = decide(store, run_id, [good["id"], bad_mode["id"]], {}, lambda kind, data: None)
    assert results == [f"#{good['id']} record 02/11/2026 saved",
                       f"#{bad_mode['id']} skipped: it has a block issue"]
    saved = records.current(store.conn, "2026-11-02")
    assert saved["origin"] == "import" and saved["source_notes"] == ""
    assert saved["operation_id"] == good["id"]
    assert saved["tasks"] == [{"text": "Set up the laptop", "project": "", "origin": "imported"},
                              {"text": "Read the handbook", "project": "", "origin": "imported"}]
    assert (saved["mode"], saved["clock_in"]) == ("WFO", "09:00:00")
    assert records.current(store.conn, "2026-11-05") is None


def test_a_rerun_makes_no_duplicates_and_touches_no_version(store):
    run_id, _ = run_import(store)
    decide(store, run_id, [op["id"] for op in store.operations(run_id)], {}, lambda k, d: None)
    before = records.history(store.conn, "2026-11-02")
    run_id, again = run_import(store)
    assert again["already_have_a_record"] == 1
    assert [op["target"] for op in store.operations(run_id)] == ["05/11/2026"]  # only the unsaved one
    assert records.history(store.conn, "2026-11-02") == before


def test_a_day_saved_after_the_preview_is_not_imported_twice(store):
    run_id, _ = run_import(store)
    good = store.operations(run_id)[0]
    records.save_version(store.conn, "2026-11-02", {"mode": "WFH"}, "log_update")
    results = decide(store, run_id, [good["id"]], {}, lambda kind, data: None)
    assert results[0] == (f"#{good['id']} record 02/11/2026 FAILED, not saved: "
                          "02/11/2026 already has a record, so it is not imported again")
    assert records.current(store.conn, "2026-11-02")["mode"] == "WFH"


def test_a_save_that_fails_partway_says_which_days_were_saved(store, monkeypatch):
    rows = sheet_rows()
    rows[(2026, 11)][4]["mode"] = "WFH"  # both days importable this time
    monkeypatch.setattr(tool.sheets, "read_month_rows",
                        lambda y, m: [dict(r) for r in rows.get((y, m), [])])
    run_id, _ = run_import(store)
    first, second = store.operations(run_id)
    real = records.save_version

    def fails_on_the_fifth(conn, day, *args, **kwargs):
        if day == "2026-11-05":
            raise OSError("disk full")
        return real(conn, day, *args, **kwargs)
    monkeypatch.setattr(records, "save_version", fails_on_the_fifth)
    results = decide(store, run_id, [first["id"], second["id"]], {}, lambda kind, data: None)
    assert results == [f"#{first['id']} record 02/11/2026 saved",
                       f"#{second['id']} record 05/11/2026 FAILED, not saved: OSError: disk full"]
    assert store.operation(second["id"])["status"] == "failed"


def test_undo_removes_only_that_imports_version(store):
    run_id, _ = run_import(store)
    good = store.operations(run_id)[0]
    decide(store, run_id, [good["id"]], {}, lambda kind, data: None)
    other = records.save_version(store.conn, "2026-11-20", {"mode": "WFO"}, "log_update")
    assert undo.undo(store, good["id"], lambda kind, data: None) == (
        f"#{good['id']} undone: the imported record for 02/11/2026 is removed.")
    assert records.current(store.conn, "2026-11-02") is None
    assert records.current(store.conn, "2026-11-20")["id"] == other
    assert len(records.history(store.conn, "2026-11-02")) == 1  # kept in history


def test_undo_refuses_when_the_day_changed_after_the_import(store):
    run_id, _ = run_import(store)
    good = store.operations(run_id)[0]
    decide(store, run_id, [good["id"]], {}, lambda kind, data: None)
    records.save_version(store.conn, "2026-11-02", {"mode": "WFH"}, "log_update")
    result = undo.undo(store, good["id"], lambda kind, data: None)
    assert result.startswith(f"#{good['id']} is not undone") and "changed after this" in result
    assert records.current(store.conn, "2026-11-02")["mode"] == "WFH"
