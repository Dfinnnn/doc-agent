"""decide() checks everything before it writes: a bad request writes nothing.

Uses a fake store with no real documents, so nothing here reaches the Sheet or the logbook.
"""

import pytest

from app.agent.approval import decision
from app.agent.approval.decision import decide, needs_choice


@pytest.fixture(autouse=True)
def logbook_not_locked(monkeypatch):
    """The lock and order checks open the logbook file; tests pretend it is free and
    in order (test_week_tables.py tests those checks themselves)."""
    monkeypatch.setattr(decision.logbook_docx, "check_writable", lambda: None)
    monkeypatch.setattr(decision, "check_logbook_plan", lambda approved: None)


class FakeStore:
    def __init__(self, ops):
        self.ops = ops
        self.conn = None  # no database; tests that reach the record save fake it
        self.updates = []  # (id, status) for every status change decide() makes

    def operations(self, run_id, status):
        return [op for op in self.ops if op["status"] == status]

    def update_operation(self, op_id, status, **details):
        self.updates.append((op_id, status))

    def update_proposal(self, op_id, proposal, issues):
        pass


def make_ops():
    """#1 has a same-date conflict, #2 has a block issue."""
    return [
        {"id": 1, "kind": "sheet_row", "target": "02/10/2026", "status": "proposed",
         "proposal": {"tasks": "x"}, "issues": [{"severity": "conflict", "text": "has content"}]},
        {"id": 2, "kind": "logbook_entry", "target": "02/10/2026", "status": "proposed",
         "proposal": {"activities": ["x"]}, "issues": [{"severity": "block", "text": "bad"}]},
    ]


def no_record(kind, data):
    pass


@pytest.mark.parametrize("chosen, choices", [
    ([9], {}),                 # a number that is not in the preview
    ([1], {}),                 # a conflict with no overwrite / append / skip answer
    ([1], {"1": "explode"}),   # an answer that is not allowed
])
def test_bad_request_writes_nothing(chosen, choices):
    store = FakeStore(make_ops())
    with pytest.raises(ValueError):
        decide(store, 1, chosen, choices, no_record)
    assert store.updates == []


def test_skip_and_block_are_not_written():
    store = FakeStore(make_ops())
    results = decide(store, 1, [1, 2], {"1": "skip"}, no_record)
    assert results == ["#1 skipped by you, not written", "#2 skipped: it has a block issue"]
    assert store.updates == [(1, "rejected"), (2, "rejected")]


def test_reject_all():
    store = FakeStore(make_ops())
    results = decide(store, 1, [], {}, no_record)
    assert results == ["#1 rejected, not written", "#2 rejected, not written"]


def test_locked_logbook_stops_before_anything_is_written(monkeypatch):
    def locked():
        raise PermissionError(13, "Permission denied", "log (Testing).docx")
    monkeypatch.setattr(decision.logbook_docx, "check_writable", locked)
    ops = make_ops()
    ops[1]["issues"] = []  # a normal logbook entry this time
    store, events = FakeStore(ops), []
    with pytest.raises(ValueError, match="Nothing was written. log \\(Testing\\).docx is open"):
        decide(store, 1, [1, 2], {"1": "overwrite"}, lambda kind, data: events.append(kind))
    assert store.updates == [] and events == []  # not even the Sheet row, no decision logged


def test_sheet_only_decision_does_not_need_the_logbook(monkeypatch):
    def locked():
        raise PermissionError(13, "Permission denied", "log.docx")
    monkeypatch.setattr(decision.logbook_docx, "check_writable", locked)
    store = FakeStore(make_ops())
    assert decide(store, 1, [1], {"1": "skip"}, no_record) == [
        "#1 skipped by you, not written", "#2 rejected, not written"]


def test_unticked_suggestions_are_left_out_before_writing(monkeypatch):
    ops = [{"id": 5, "kind": "sheet_row", "target": "10/11/2026", "status": "proposed",
            "issues": [], "proposal": {"tasks": "x", "learnings": "y", "next_steps": "z",
                                       "suggested": ["learnings", "next_steps"]}}]
    written = []
    monkeypatch.setattr(decision, "execute", lambda op, choice: (written.append(op["proposal"]), ({}, {}))[1])
    monkeypatch.setattr(decision.readback, "intended", lambda *a: {})  # not about the read-back (Part 17)
    monkeypatch.setattr(decision.readback, "differences", lambda *a: [])
    store = FakeStore(ops)
    decide(store, 1, [5], {}, no_record, omit={"5": ["learnings"]})
    assert written == [{"tasks": "x", "next_steps": "z", "suggested": ["next_steps"]}]


def test_only_suggested_fields_can_be_left_out():
    ops = [{"id": 5, "kind": "sheet_row", "target": "10/11/2026", "status": "proposed",
            "issues": [], "proposal": {"tasks": "x", "suggested": []}}]
    store = FakeStore(ops)
    with pytest.raises(ValueError, match="only suggested fields can be left out, not tasks"):
        decide(store, 1, [5], {}, no_record, omit={"5": ["tasks"]})
    assert store.updates == []


def test_needs_choice():
    conflict, block = make_ops()
    assert needs_choice(conflict) == "conflict"
    assert needs_choice(block) is None  # it will not be written anyway
    refine = {**conflict, "proposal": {"tasks": "x", "overwrite": True}}
    assert needs_choice(refine) is None  # a refine of an existing entry is a chosen overwrite
    font = {"id": 3, "kind": "setting", "target": "font", "issues": [], "proposal": {}}
    assert needs_choice(font) == "scope"
    signed = {**font, "target": "signed_up_to_week"}
    assert needs_choice(signed) is None


# ---- one logbook backup per approval, before the first logbook write ----

def logbook_ops():
    return [{"id": op_id, "kind": "logbook_entry", "target": day, "status": "proposed",
             "proposal": {"activities": ["x"]}, "issues": []}
            for op_id, day in ((3, "02/10/2026"), (4, "05/10/2026"))]


def test_one_backup_before_the_first_logbook_write(monkeypatch):
    steps, events = [], []
    monkeypatch.setattr(decision.logbook_docx, "backup", lambda: steps.append("backup") or "copy.docx")
    monkeypatch.setattr(decision, "execute", lambda op, choice: (steps.append(op["id"]), ({}, {}))[1])
    monkeypatch.setattr(decision.readback, "intended", lambda *a: {})  # not about the read-back (Part 17)
    monkeypatch.setattr(decision.readback, "differences", lambda *a: [])
    decide(FakeStore(logbook_ops()), 1, [3, 4], {}, lambda kind, data: events.append((kind, data)))
    assert steps == ["backup", 3, 4]
    assert ("backup", {"file": "copy.docx"}) in events


def test_a_sheet_only_approval_makes_no_backup(monkeypatch):
    def no_backup():
        raise AssertionError("a Sheet row must not back up the logbook")
    monkeypatch.setattr(decision.logbook_docx, "backup", no_backup)
    monkeypatch.setattr(decision, "execute", lambda op, choice: ({}, {}))
    monkeypatch.setattr(decision.readback, "intended", lambda *a: {})  # not about the read-back (Part 17)
    monkeypatch.setattr(decision.readback, "differences", lambda *a: [])
    monkeypatch.setattr(decision, "save_from_write", lambda conn, op, after: 1)  # test_record_on_approval.py
    sheet =[{"id": 5, "kind": "sheet_row", "target": "10/11/2026", "status": "proposed",
              "issues": [], "proposal": {"tasks": "x"}}]
    assert decide(FakeStore(sheet), 1, [5], {}, no_record) == ["#5 sheet_row 10/11/2026 written (write)"]


def test_no_logbook_write_without_a_backup(monkeypatch):
    def fails():
        raise OSError("disk full")
    monkeypatch.setattr(decision.logbook_docx, "backup", fails)
    written = []
    monkeypatch.setattr(decision, "execute", lambda op, choice: (written.append(op["id"]), ({}, {}))[1])
    monkeypatch.setattr(decision.readback, "intended", lambda *a: {})  # not about the read-back (Part 17)
    monkeypatch.setattr(decision.readback, "differences", lambda *a: [])
    store = FakeStore(logbook_ops())
    results = decide(store, 1, [3, 4], {}, no_record)
    assert written == []
    assert results == [f"#{i} FAILED, nothing written: the logbook backup could not be made "
                       "(OSError: disk full)" for i in (3, 4)]
    assert store.updates == [(3, "failed"), (4, "failed")]
