"""Part 22: undo puts the day's record back as well as the Sheet row.
A real store in a temp folder; the Sheet is a dict, nothing reaches Google."""

import pytest

from app.agent.approval import decision, undo
from app.agent.approval.decision import decide
from app.store import records
from app.store.db import Store

DAY, ISO = "10/11/2026", "2026-11-10"
EMPTY = {"clock_in": "", "clock_out": "", "break_time": "", "mode": "",
         "tasks": "", "challenges": "", "learnings": "", "next_steps": ""}


@pytest.fixture
def sheet(monkeypatch):
    """The Sheet row for DAY, held in a dict that the fake write and read use."""
    row = dict(EMPTY)
    monkeypatch.setattr(decision.logbook_docx, "check_writable", lambda: None)
    monkeypatch.setattr(decision, "check_logbook_plan", lambda approved: None)

    def execute(op, choice):
        before = dict(row)
        row.update({k: v for k, v in op["proposal"].items() if k in EMPTY})
        return before, dict(row)
    monkeypatch.setattr(decision, "execute", execute)
    monkeypatch.setattr(undo, "current_value", lambda op: dict(row))
    monkeypatch.setattr(undo.sheets, "write_day", lambda day, overwrite, **values: row.update(values))
    return row


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path / "agent.db")


def approve(store, tasks, origin="log_update"):
    run_id = store.start_run("test", "fake", "fake")
    op_id = store.add_operation(run_id, "sheet_row", DAY, {
        "date": DAY, "mode": "WFO", "tasks": tasks, "source": tasks, "origin": origin,
        "overwrite": True}, [])
    decide(store, run_id, [op_id], {}, lambda kind, data: None)
    return op_id


def tasks_now(store):
    record = records.current(store.conn, ISO)
    return None if record is None else [t["text"] for t in record["tasks"]]


def test_undoing_the_first_write_leaves_no_record(store, sheet):
    op_id = approve(store, "Fixed login")
    assert undo.undo(store, op_id, lambda kind, data: None) == f"#{op_id} undone: {DAY} is back to its old value."
    assert tasks_now(store) is None
    assert sheet["tasks"] == ""
    assert len(records.history(store.conn, ISO)) == 1  # the undone version is kept


def test_undoing_a_later_write_puts_the_earlier_record_back(store, sheet):
    approve(store, "Fixed login")
    second = approve(store, "Fixed login properly", origin="refine")
    undo.undo(store, second, lambda kind, data: None)
    assert tasks_now(store) == ["Fixed login"]
    history = records.history(store.conn, ISO)
    assert [v["origin"] for v in history] == ["log_update", "refine", "undo"]  # history only grows
    assert history[-1]["operation_id"] == second


def test_undo_refuses_when_the_record_changed_later(store, sheet, monkeypatch):
    first = approve(store, "Fixed login")
    approve(store, "Fixed login properly", origin="refine")
    # pretend the Sheet still holds what #first wrote, so only the record check can stop it
    monkeypatch.setattr(undo, "current_value", lambda op: dict(op["after"]))
    result = undo.undo(store, first, lambda kind, data: None)
    assert "record was changed after it" in result
    assert store.operation(first)["status"] == "written"
    assert tasks_now(store) == ["Fixed login properly"]


def test_a_record_that_cannot_be_put_back_is_said_plainly(store, sheet, monkeypatch):
    op_id = approve(store, "Fixed login")

    def broken(conn, version_id, operation_id):
        raise ValueError("database is locked")
    monkeypatch.setattr(undo.records, "undo_version", broken)
    events = []
    result = undo.undo(store, op_id, lambda kind, data: events.append(kind))
    assert result.endswith("But the day's record was NOT put back: database is locked")
    assert sheet["tasks"] == ""  # the Sheet is back
    assert "record_restore_failed" in events


def test_a_failed_sheet_undo_leaves_the_record(store, sheet, monkeypatch):
    op_id = approve(store, "Fixed login")

    def fails(day, overwrite, **values):
        raise OSError("Sheet unreachable")
    monkeypatch.setattr(undo.sheets, "write_day", fails)
    assert undo.undo(store, op_id, lambda kind, data: None).startswith(f"Undo of #{op_id} FAILED")
    assert tasks_now(store) == ["Fixed login"]


def test_undo_version_refuses_a_version_that_is_not_current(store, sheet):
    first = approve(store, "Fixed login")
    approve(store, "Fixed login properly", origin="refine")
    with pytest.raises(ValueError, match="changed after this"):
        records.undo_version(store.conn, records.saved_by(store.conn, first)["id"], first)
    assert tasks_now(store) == ["Fixed login properly"]
