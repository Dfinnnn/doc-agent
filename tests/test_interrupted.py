"""Part 17 (A7): a crash between "approved" and "written" leaves no stuck change.
The next start marks it interrupted, touching no document."""

import pytest

from app.agent.approval import decision
from app.agent.approval.decision import decide
from app.store.db import INTERRUPTED, Store

DAY = "10/11/2026"


class Crash(BaseException):
    """Stands for the process stopping (power cut, closed window) mid-write."""


def test_a_crash_mid_write_is_marked_interrupted_at_the_next_start(tmp_path, monkeypatch):
    path = tmp_path / "agent.db"
    store = Store(path)
    run_id = store.start_run("t", "fake", "fake")
    op_id = store.add_operation(run_id, "sheet_row", DAY, {"date": DAY, "tasks": "x", "mode": "WFO"}, [])
    monkeypatch.setattr(decision.logbook_docx, "check_writable", lambda: None)
    monkeypatch.setattr(decision, "check_logbook_plan", lambda approved: None)

    def crash(op, choice):
        raise Crash()
    monkeypatch.setattr(decision, "execute", crash)
    with pytest.raises(Crash):
        decide(store, run_id, [op_id], {}, lambda kind, data: None)
    assert store.operation(op_id)["status"] == "approved"   # stuck, as before Part 17
    store.conn.close()

    # The next start: no document may be read or written, nothing retried or undone
    from app.agent.approval import undo, writing
    for module, name in [(writing, "execute"), (undo, "current_value"), (undo, "undo")]:
        monkeypatch.setattr(module, name, lambda *a, **k: pytest.fail("a document was touched"))
    restarted = Store(path)
    assert restarted.operation(op_id)["status"] == "approved"  # opening alone changes nothing
    assert restarted.mark_interrupted() == [op_id]
    op = restarted.operation(op_id)
    assert op["status"] == INTERRUPTED and "Check this one" in op["error"]
    assert "interrupted" in [e["kind"] for e in restarted.events(run_id)]
    assert restarted.mark_interrupted() == []                  # once: nothing left to mark
