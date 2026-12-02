"""Undo puts the old value back, after one logbook backup per undo command.
The documents are fakes here: nothing reaches the Sheet or a logbook file."""

from app.agent import approval
from app.store.db import UNDONE, WRITTEN


class FakeStore:
    def __init__(self, ops):
        self.ops = {op["id"]: op for op in ops}
        self.updates = []

    def operation(self, op_id):
        return self.ops.get(op_id)

    def update_operation(self, op_id, status, **fields):
        self.updates.append((op_id, status))


def written_entry(op_id, day):
    return {"id": op_id, "kind": "logbook_entry", "target": day, "status": WRITTEN,
            "proposal": {}, "before": {"date_text": "", "activities": ""},
            "after": {"date_text": day, "activities": "• task"}}


def fake_logbook(monkeypatch, days):
    """A logbook held in a dict: {day text: {"date_text", "activities"}}."""
    monkeypatch.setattr(approval, "current_value", lambda op: dict(days[op["target"]]))

    def restore(day, date_text, activities):
        days[f"{day:%d/%m/%Y}"] = {"date_text": date_text, "activities": activities}
    monkeypatch.setattr(approval.logbook_docx, "restore_entry", restore)


def test_one_backup_per_undo_command(monkeypatch):
    days = {d: {"date_text": d, "activities": "• task"} for d in ("02/10/2026", "05/10/2026")}
    fake_logbook(monkeypatch, days)
    backups = []
    monkeypatch.setattr(approval.logbook_docx, "backup", lambda: backups.append(1) or "copy.docx")
    store = FakeStore([written_entry(3, "02/10/2026"), written_entry(4, "05/10/2026")])
    shared = {}
    results = [approval.undo(store, op_id, lambda kind, data: None, shared) for op_id in (4, 3)]
    assert backups == [1]
    assert results == ["#4 undone: 05/10/2026 is back to its old value.",
                       "#3 undone: 02/10/2026 is back to its old value."]
    assert store.updates == [(4, UNDONE), (3, UNDONE)]
    assert days["02/10/2026"] == {"date_text": "", "activities": ""}


def test_no_undo_without_a_backup(monkeypatch):
    days = {"02/10/2026": {"date_text": "02/10/2026", "activities": "• task"}}
    fake_logbook(monkeypatch, days)

    def fails():
        raise OSError("disk full")
    monkeypatch.setattr(approval.logbook_docx, "backup", fails)
    store = FakeStore([written_entry(3, "02/10/2026")])
    result = approval.undo(store, 3, lambda kind, data: None)
    assert result.startswith("Undo of #3 FAILED, nothing confirmed")
    assert days["02/10/2026"]["activities"] == "• task"  # not restored
    assert store.updates == []
