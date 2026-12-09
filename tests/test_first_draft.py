"""Part 23: a refined draft keeps its first version (scope-v2 §4: not overwritten)."""

import pytest

from app.agent.approval import decision
from app.agent.approval.decision import decide
from app.agent.approval.preview import describe, first_draft
from app.store import migrations
from app.store.db import Store


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path / "agent.db")


def sheet_op(store, proposal):
    run_id = store.start_run("t", "f", "f")
    return run_id, store.add_operation(run_id, "sheet_row", "10/11/2026", proposal, [])


def test_a_refined_draft_keeps_its_first_version_across_two_refines(store):
    run_id, op_id = sheet_op(store, {"tasks": "Fixed the login page successfully"})
    store.update_proposal(op_id, {"tasks": "Fixed the login page"}, [])
    store.update_proposal(op_id, {"tasks": "Fixed login"}, [])
    op = store.operation(op_id)
    assert op["proposal"] == {"tasks": "Fixed login"}
    assert op["first_proposal"] == {"tasks": "Fixed the login page successfully"}
    assert first_draft(op) == {"tasks": "Fixed the login page successfully"}
    assert "first draft tasks: Fixed the login page successfully" in describe(op)


def test_a_draft_never_changed_has_no_first_version(store):
    run_id, op_id = sheet_op(store, {"tasks": "x"})
    op = store.operation(op_id)
    assert op["first_proposal"] is None and first_draft(op) is None


def test_leaving_out_a_suggestion_also_keeps_the_original(store, monkeypatch):
    monkeypatch.setattr(decision.logbook_docx, "check_writable", lambda: None)
    monkeypatch.setattr(decision, "check_logbook_plan", lambda approved: None)
    monkeypatch.setattr(decision, "execute", lambda op, choice: ({}, {}))
    monkeypatch.setattr(decision.readback, "intended", lambda *a: {})  # not about the read-back (Part 17)
    monkeypatch.setattr(decision.readback, "differences", lambda *a: [])
    monkeypatch.setattr(decision, "save_from_write", lambda conn, op, after: 1)
    original = {"tasks": "x", "learnings": "y", "suggested": ["learnings"]}
    run_id, op_id = sheet_op(store, original)
    store.update_proposal(op_id, {**original, "tasks": "x refined"}, [])  # a refine first
    decide(store, run_id, [op_id], {}, lambda kind, data: None, omit={str(op_id): ["learnings"]})
    op = store.operation(op_id)
    assert "learnings" not in op["proposal"]
    assert op["first_proposal"] == original  # set once, by the refine; the omit did not touch it


def test_leaving_out_a_suggestion_alone_keeps_the_original(store, monkeypatch):
    monkeypatch.setattr(decision.logbook_docx, "check_writable", lambda: None)
    monkeypatch.setattr(decision, "check_logbook_plan", lambda approved: None)
    monkeypatch.setattr(decision, "execute", lambda op, choice: ({}, {}))
    monkeypatch.setattr(decision.readback, "intended", lambda *a: {})  # not about the read-back (Part 17)
    monkeypatch.setattr(decision.readback, "differences", lambda *a: [])
    monkeypatch.setattr(decision, "save_from_write", lambda conn, op, after: 1)
    original = {"tasks": "x", "learnings": "y", "suggested": ["learnings"]}
    run_id, op_id = sheet_op(store, original)
    decide(store, run_id, [op_id], {}, lambda kind, data: None, omit={str(op_id): ["learnings"]})
    assert store.operation(op_id)["first_proposal"] == original


def test_a_v4_database_gets_the_first_draft_column(tmp_path, monkeypatch):
    real = migrations.load_migrations
    monkeypatch.setattr(migrations, "load_migrations", lambda: real()[:4])
    path = tmp_path / "agent.db"
    old = Store(path)
    run_id = old.start_run("t", "f", "f")
    op_id = old.add_operation(run_id, "sheet_row", "10/11/2026", {"tasks": "x"}, [])
    old.conn.close()
    monkeypatch.setattr(migrations, "load_migrations", real)
    new = Store(path)
    assert new.operation(op_id)["first_proposal"] is None
    new.update_proposal(op_id, {"tasks": "y"}, [])
    assert new.operation(op_id)["first_proposal"] == {"tasks": "x"}
