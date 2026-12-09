"""Part 17 (P3): a change is "written" only when the document reads back as meant.
Each evening-out rule is tested, and so are the differences it must not hide."""

import pytest

from app.agent.approval import decision, readback
from app.agent.approval.decision import decide
from app.store import records
from app.store.db import MISMATCH, WRITTEN, Store

S = "sheet_row"
L = "logbook_entry"


# ---- the rules, one by one ----

@pytest.mark.parametrize("a,b", [("08:00", "08:00:00"), ("8:00", "08:00"), ("", "")])
def test_times_in_any_form_are_the_same(a, b):
    assert readback.differences(S, {"clock_in": a}, {"clock_in": b}) == []


def test_a_different_time_is_found():
    assert readback.differences(S, {"clock_in": "08:00"}, {"clock_in": "08:30:00"})


def test_line_endings_and_outer_spaces_are_evened_out():
    assert readback.differences(S, {"tasks": "A\nB"}, {"tasks": "  A \r\nB\n"}) == []


def test_blank_lines_are_evened_out():
    assert readback.differences(S, {"tasks": "A\nB"}, {"tasks": "A\n\n\nB"}) == []


@pytest.mark.parametrize("read", ["•A\n•  B", "* A\n- B", "• A\n• B"])
def test_the_bullet_sign_and_its_spaces_are_evened_out(read):
    assert readback.differences(L, {"activities": "• A\n• B"}, {"activities": read}) == []


def test_a_missing_bullet_is_still_a_difference():
    assert readback.differences(L, {"activities": "On leave"}, {"activities": "• On leave"})


@pytest.mark.parametrize("meant,read", [("Fixed login", "fixed login"),   # case
                                        ("Fixed login", "Fixed logins"),  # wording
                                        ("A\nB", "B\nA"),                 # order
                                        ("A B", "A  B")])                 # inner spaces
def test_case_wording_order_and_inner_spaces_are_never_hidden(meant, read):
    assert readback.differences(S, {"tasks": meant}, {"tasks": read})


def test_the_difference_names_the_field_and_what_reads_back():
    found = readback.differences(S, {"tasks": "A", "mode": "WFO"}, {"tasks": "B", "mode": "WFO"})
    assert found == ["tasks reads back as 'B' (meant 'A')"]


# ---- decide: both outcomes for a Sheet row and a logbook entry ----

DAY, ISO = "10/11/2026", "2026-11-10"
EMPTY = {"clock_in": "", "clock_out": "", "break_time": "", "mode": "",
         "tasks": "", "challenges": "", "learnings": "", "next_steps": ""}


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path / "agent.db")


def run(store, monkeypatch, kind, proposal, read_back):
    monkeypatch.setattr(decision.logbook_docx, "check_writable", lambda: None)
    monkeypatch.setattr(decision, "check_logbook_plan", lambda approved: None)
    monkeypatch.setattr(decision, "backup_logbook", lambda backups, record: None)
    before = EMPTY if kind == S else {"date_text": "", "activities": ""}
    monkeypatch.setattr(decision, "execute", lambda op, choice: (dict(before), dict(read_back)))
    run_id = store.start_run("t", "fake", "fake")
    op_id = store.add_operation(run_id, kind, DAY, proposal, [])
    results = decide(store, run_id, [op_id], {}, lambda kind, data: None)
    return store.operation(op_id), results[0]


SHEET = {"date": DAY, "mode": "WFO", "clock_in": "08:00", "tasks": "Fixed login",
         "source": "Fixed login", "origin": "log_update"}


def test_sheet_row_that_reads_back_as_meant_is_written(store, monkeypatch):
    op, line = run(store, monkeypatch, S, SHEET,
                   {**EMPTY, "mode": "WFO", "clock_in": "08:00:00", "tasks": "Fixed login"})
    assert op["status"] == WRITTEN and "written" in line
    assert records.current(store.conn, ISO) is not None


def test_sheet_row_that_reads_back_differently_is_a_mismatch(store, monkeypatch):
    read = {**EMPTY, "mode": "WFO", "clock_in": "08:00:00", "tasks": "Fixed logn"}
    op, line = run(store, monkeypatch, S, SHEET, read)
    assert op["status"] == MISMATCH
    assert op["after"] == read and op["before"] == EMPTY     # the real read-back, for undo
    assert "written, but tasks reads back as 'Fixed logn'" in line
    assert "record was NOT saved" in line
    assert records.current(store.conn, ISO) is None           # no record from a mismatch


LOGBOOK = {"date": DAY, "activities": ["Fixed login", "Wrote tests"]}


def test_logbook_entry_that_reads_back_as_meant_is_written(store, monkeypatch):
    op, _ = run(store, monkeypatch, L, LOGBOOK,
                {"date_text": DAY, "activities": "• Fixed login\n• Wrote tests"})
    assert op["status"] == WRITTEN


def test_logbook_entry_that_reads_back_differently_is_a_mismatch(store, monkeypatch):
    read = {"date_text": DAY, "activities": "• Fixed login"}
    op, line = run(store, monkeypatch, L, LOGBOOK, read)
    assert op["status"] == MISMATCH and op["after"] == read
    assert "activities reads back as" in line
