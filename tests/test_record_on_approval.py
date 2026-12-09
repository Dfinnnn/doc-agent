"""Part 22: an approved Sheet row saves the day's record, built from what was read back.
A real store in a temp folder; the document write itself is faked, nothing reaches the Sheet."""

import pytest

from app.agent.approval import decision
from app.agent.approval.decision import decide
from app.store import records
from app.store.db import Store

DAY, ISO = "10/11/2026", "2026-11-10"
READ_BACK = {"clock_in": "09:00", "clock_out": "18:00", "break_time": "01:00", "mode": "WFO",
             "tasks": "Fixed the login page\nWrote tests", "challenges": "",
             "learnings": "How sessions expire", "next_steps": ""}


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setattr(decision.logbook_docx, "check_writable", lambda: None)
    monkeypatch.setattr(decision, "check_logbook_plan", lambda approved: None)
    return Store(tmp_path / "agent.db")


def propose(store, proposal, issues=()):
    run_id = store.start_run("test", "fake", "fake")
    op_id = store.add_operation(run_id, "sheet_row", DAY, proposal, list(issues))
    return run_id, op_id


def writes(monkeypatch, after=READ_BACK, fails=False):
    def execute(op, choice):
        if fails:
            raise OSError("Sheet unreachable")
        return {}, dict(after)
    monkeypatch.setattr(decision, "execute", execute)
    monkeypatch.setattr(decision.readback, "intended", lambda *a: {})  # not about the read-back (Part 17)
    monkeypatch.setattr(decision.readback, "differences", lambda *a: [])


def log_update(**extra):
    return {"date": DAY, "tasks": "Fixed the login page", "learnings": "How sessions expire",
            "source": "fixed login, wrote tests", "origin": "log_update",
            "suggested": ["learnings"], **extra}


def test_a_written_row_saves_a_record_from_the_read_back(store, monkeypatch):
    writes(monkeypatch)
    run_id, op_id = propose(store, log_update())
    events = []
    results = decide(store, run_id, [op_id], {}, lambda kind, data: events.append(kind))
    assert results == [f"#{op_id} sheet_row {DAY} written (write)"]
    record = records.current(store.conn, ISO)
    # the read-back, not the proposal: "Wrote tests" is only in what the Sheet holds now
    assert [t["text"] for t in record["tasks"]] == ["Fixed the login page", "Wrote tests"]
    assert record["tasks"][0]["origin"] == "notes"
    assert record["learnings"] == [{"text": "How sessions expire", "origin": "suggested"}]
    assert record["operation_id"] == op_id and record["origin"] == "log_update"
    assert record["source_notes"] == "fixed login, wrote tests"
    assert "record_saved" in events


def origins(store, field):
    return [(i["text"], i["origin"]) for i in records.current(store.conn, ISO)[field]]


def test_with_no_earlier_record_lines_this_change_did_not_write_are_imported(store, monkeypatch):
    writes(monkeypatch)
    run_id, op_id = propose(store, log_update())
    decide(store, run_id, [op_id], {}, lambda kind, data: None)
    assert origins(store, "tasks") == [("Fixed the login page", "notes"), ("Wrote tests", "imported")]


def test_an_untouched_field_keeps_its_earlier_origins(store, monkeypatch):
    writes(monkeypatch)
    run_id, op_id = propose(store, log_update())
    decide(store, run_id, [op_id], {}, lambda kind, data: None)
    # a second change writes only tasks; learnings stays as is in the Sheet
    writes(monkeypatch, after={**READ_BACK, "tasks": "Fixed the login page\nWrote tests\nDeployed"})
    run_id, op_id = propose(store, {"date": DAY, "tasks": "Deployed", "source": "deployed",
                                    "origin": "log_update"})
    decide(store, run_id, [op_id], {"%d" % op_id: "append"}, lambda kind, data: None)
    assert origins(store, "learnings") == [("How sessions expire", "suggested")]  # not upgraded


def test_append_keeps_old_lines_origins_and_marks_only_the_new_ones(store, monkeypatch):
    writes(monkeypatch)
    run_id, op_id = propose(store, log_update())
    decide(store, run_id, [op_id], {}, lambda kind, data: None)
    writes(monkeypatch, after={**READ_BACK, "learnings": "How sessions expire\nHow tokens refresh"})
    run_id, op_id = propose(store, {"date": DAY, "learnings": "How tokens refresh",
                                    "source": "tokens", "origin": "log_update"},
                            [{"severity": "conflict", "text": "has content"}])
    decide(store, run_id, [op_id], {str(op_id): "append"}, lambda kind, data: None)
    assert origins(store, "learnings") == [("How sessions expire", "suggested"),
                                           ("How tokens refresh", "notes")]


def refine(store, monkeypatch, read_back, **fields):
    """Log the day first (learnings is a suggestion), then refine it."""
    writes(monkeypatch)
    run_id, op_id = propose(store, log_update())
    decide(store, run_id, [op_id], {}, lambda kind, data: None)
    writes(monkeypatch, after={**READ_BACK, **read_back})
    run_id, op_id = propose(store, {"date": DAY, **fields, "source": "x", "overwrite": True,
                                    "origin": "refine"})
    decide(store, run_id, [op_id], {}, lambda kind, data: None)


def test_a_reworded_suggested_line_stays_suggested(store, monkeypatch):
    refine(store, monkeypatch, {"learnings": "How login sessions expire"},
           learnings="How login sessions expire")
    assert origins(store, "learnings") == [("How login sessions expire", "suggested")]


def test_a_refine_that_merges_lines_takes_the_weakest_origin(store, monkeypatch):
    # tasks: "Fixed the login page" (notes) + "Wrote tests" (imported) merged into one line
    refine(store, monkeypatch, {"tasks": "Fixed the login page and wrote tests"},
           tasks="Fixed the login page and wrote tests")
    assert origins(store, "tasks") == [("Fixed the login page and wrote tests", "imported")]


def test_a_merge_with_a_suggested_line_gives_suggested(store, monkeypatch):
    writes(monkeypatch, after={**READ_BACK, "learnings": "How sessions expire\nHow cookies work"})
    run_id, op_id = propose(store, log_update(learnings="How sessions expire\nHow cookies work"))
    decide(store, run_id, [op_id], {}, lambda kind, data: None)  # both suggested
    writes(monkeypatch, after={**READ_BACK, "learnings": "How sessions and cookies work"})
    run_id, op_id = propose(store, {"date": DAY, "learnings": "How sessions and cookies work",
                                    "source": "x", "overwrite": True, "origin": "refine"})
    decide(store, run_id, [op_id], {}, lambda kind, data: None)
    assert origins(store, "learnings") == [("How sessions and cookies work", "suggested")]


def test_a_reworded_notes_only_field_stays_notes(store, monkeypatch):
    writes(monkeypatch, after={**READ_BACK, "tasks": "Fixed the login page"})
    run_id, op_id = propose(store, log_update())
    decide(store, run_id, [op_id], {}, lambda kind, data: None)
    writes(monkeypatch, after={**READ_BACK, "tasks": "Fixed the login page bug"})
    run_id, op_id = propose(store, {"date": DAY, "tasks": "Fixed the login page bug",
                                    "source": "x", "overwrite": True, "origin": "refine"})
    decide(store, run_id, [op_id], {}, lambda kind, data: None)
    assert origins(store, "tasks") == [("Fixed the login page bug", "notes")]


def test_a_rejected_row_saves_nothing(store, monkeypatch):
    writes(monkeypatch)
    run_id, op_id = propose(store, log_update())
    decide(store, run_id, [], {}, lambda kind, data: None)
    assert records.current(store.conn, ISO) is None


def test_a_blocked_row_saves_nothing(store, monkeypatch):
    writes(monkeypatch)
    run_id, op_id = propose(store, log_update(), [{"severity": "block", "text": "bad"}])
    decide(store, run_id, [op_id], {}, lambda kind, data: None)
    assert records.current(store.conn, ISO) is None


def test_a_failed_write_saves_nothing(store, monkeypatch):
    writes(monkeypatch, fails=True)
    run_id, op_id = propose(store, log_update())
    results = decide(store, run_id, [op_id], {}, lambda kind, data: None)
    assert "FAILED" in results[0]
    assert records.current(store.conn, ISO) is None


def test_a_record_that_cannot_be_saved_is_said_plainly(store, monkeypatch):
    writes(monkeypatch, after={**READ_BACK, "mode": "Typed by hand"})
    run_id, op_id = propose(store, log_update())
    events = []
    results = decide(store, run_id, [op_id], {}, lambda kind, data: events.append(kind))
    assert results[0].startswith(f"#{op_id} sheet_row {DAY} written (write), but the day's record was NOT saved")
    assert "Typed by hand" in results[0]
    assert store.operation(op_id)["status"] == "written"  # the Sheet write still happened
    assert "record_failed" in events and records.current(store.conn, ISO) is None


def test_a_row_without_its_command_saves_no_record(store, monkeypatch):
    writes(monkeypatch)
    run_id, op_id = propose(store, {"date": DAY, "tasks": "x"})  # no origin
    results = decide(store, run_id, [op_id], {}, lambda kind, data: None)
    assert "record was NOT saved" in results[0]
    assert records.current(store.conn, ISO) is None


def test_a_refine_keeps_the_notes_of_the_version_before(store, monkeypatch):
    writes(monkeypatch)
    run_id, op_id = propose(store, log_update())
    decide(store, run_id, [op_id], {}, lambda kind, data: None)
    first = records.current(store.conn, ISO)
    run_id, op_id = propose(store, {"date": DAY, "tasks": "Fixed the login page.",
                                    "source": "Fixed the login page", "overwrite": True,
                                    "origin": "refine"})
    decide(store, run_id, [op_id], {}, lambda kind, data: None)
    now = records.current(store.conn, ISO)
    assert now["origin"] == "refine" and now["previous_version"] == first["id"]
    assert now["source_notes"] == "fixed login, wrote tests"


def test_write_sheet_rows_saves_empty_notes_and_sets_its_own_origin(store, monkeypatch):
    from app.tools import write_tools
    monkeypatch.setattr(write_tools.sheets, "list_tabs", lambda: [])
    saved = []
    monkeypatch.setattr(write_tools, "save_proposal",
                        lambda kind, target, proposal, issues: saved.append(proposal))
    write_tools.write_sheet_rows([{"date": DAY, "mode": "WFO", "clock_in": "09:00",
                                   "clock_out": "18:00", "break_time": "01:00",
                                   "origin": "import"}])  # the model cannot choose the origin
    assert saved[0]["origin"] == "write_sheet_rows"
    writes(monkeypatch)
    run_id, op_id = propose(store, saved[0])
    decide(store, run_id, [op_id], {}, lambda kind, data: None)
    assert records.current(store.conn, ISO)["source_notes"] == ""
