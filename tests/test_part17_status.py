"""Part 17: honest statuses. Mismatch can be undone (with the normal check);
interrupted cannot, until the user says "checked #n". A real store in tmp_path."""

import pytest

from app.agent.approval import undo
from app.agent.loop import checked_targets, undo_targets
from app.store.db import CHECKED, INTERRUPTED, MISMATCH, UNDONE, WRITTEN, Store

DAY = "10/11/2026"
BEFORE = {"clock_in": "", "clock_out": "", "break_time": "", "mode": "",
          "tasks": "", "challenges": "", "learnings": "", "next_steps": ""}


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path / "agent.db")


def sheet_op(store, status, after):
    run_id = store.start_run("t", "fake", "fake")
    op_id = store.add_operation(run_id, "sheet_row", DAY, {"date": DAY, "tasks": "x"}, [])
    store.update_operation(op_id, status, before=BEFORE, after=after)
    return op_id


def events(store, op_id):
    return [e["kind"] for e in store.events(store.operation(op_id)["run_id"])]


def no_documents(monkeypatch):
    monkeypatch.setattr(undo, "current_value", lambda op: pytest.fail("a document was read"))
    monkeypatch.setattr(undo.sheets, "write_day", lambda *a, **k: pytest.fail("a document was written"))


def test_interrupted_cannot_be_undone(store, monkeypatch):
    no_documents(monkeypatch)
    op_id = sheet_op(store, INTERRUPTED, None)
    message = undo.undo(store, op_id, lambda k, d: None)
    assert "interrupted" in message and f"checked #{op_id}" in message
    assert store.operation(op_id)["status"] == INTERRUPTED


def test_mismatch_can_be_undone_with_the_normal_check(store, monkeypatch):
    read_back = {**BEFORE, "tasks": "x (typed differently)"}
    op_id = sheet_op(store, MISMATCH, read_back)
    row = dict(read_back)
    monkeypatch.setattr(undo, "current_value", lambda op: dict(row))
    monkeypatch.setattr(undo.sheets, "write_day", lambda day, overwrite, **v: row.update(v))
    message = undo.undo(store, op_id, lambda k, d: None)
    assert "undoing a change that read back differently" in message
    assert store.operation(op_id)["status"] == UNDONE and row == BEFORE


def test_mismatch_undo_still_refuses_a_later_edit(store, monkeypatch):
    op_id = sheet_op(store, MISMATCH, {**BEFORE, "tasks": "as read back"})
    monkeypatch.setattr(undo, "current_value", lambda op: {**BEFORE, "tasks": "edited later"})
    monkeypatch.setattr(undo.sheets, "write_day", lambda *a, **k: pytest.fail("written"))
    assert "changed after it was written" in undo.undo(store, op_id, lambda k, d: None)


def test_plain_undo_includes_mismatch(store):
    op_id = sheet_op(store, MISMATCH, BEFORE)
    assert undo_targets("undo", store) == [op_id]


def test_checked_marks_an_interrupted_change_and_touches_nothing(store, monkeypatch):
    no_documents(monkeypatch)
    op_id = sheet_op(store, INTERRUPTED, None)
    seen = []
    message = undo.mark_checked(store, op_id, lambda kind, data: seen.append((kind, data)))
    assert "checked by you" in message
    assert store.operation(op_id)["status"] == CHECKED
    assert seen == [("checked", {"operation": op_id})]


@pytest.mark.parametrize("status", [WRITTEN, MISMATCH, UNDONE, "proposed", "failed", CHECKED])
def test_checked_only_works_on_interrupted(store, status):
    op_id = sheet_op(store, status, BEFORE)
    assert "not interrupted" in undo.mark_checked(store, op_id, lambda k, d: None)
    assert store.operation(op_id)["status"] == status


def test_checked_command_words():
    assert checked_targets("checked #6") == [6]
    assert checked_targets(" Checked 6, 7 ") == [6, 7]
    assert checked_targets("checked the logbook") is None


def test_checked_api_button(store, monkeypatch):
    import json
    import app.api.main as main
    from tests.asgi import request
    op_id = sheet_op(store, INTERRUPTED, None)

    class Session:
        def __init__(self):
            self.store = store

        def recorder(self, run_id):
            return lambda kind, data: store.log(run_id, kind, data)
    monkeypatch.setattr(main, "get_session", Session)
    status, _, body = request(main.app, "POST", f"/api/operations/{op_id}/checked", json={})
    assert status == 200 and "checked by you" in json.loads(body)["result"]
    assert store.operation(op_id)["status"] == CHECKED
    assert "checked" in events(store, op_id)
