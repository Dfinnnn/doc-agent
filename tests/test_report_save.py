"""Part 24: saving a report. A new file in "doc-agent reports" next to the logbook, never an
overwrite, never outside that folder; undo removes only an unchanged file this app made.
Every path here is under tmp_path; the real logbook folder is never used."""

from datetime import date
from pathlib import Path

import pytest
from docx import Document

from app import config
from app.agent.approval.decision import decide
from app.agent.approval.undo import undo
from app.reports import profile, save
from app.store.db import Store, UNDONE, WRITTEN

PROFILE = profile.load()
TODAY = date(2026, 12, 9)
DRAFT = {"kind": "weekly", "label": "Week 3", "start": "2026-08-31", "end": "2026-09-06",
         "days_used": 1, "sections": [
             {"number": 3, "title": "Work done, month by month", "blank": None, "groups": [
                 {"heading": "August 2026", "points": [
                     {"id": "s3g1p1", "text": "Built the export (31/08)", "issues": [],
                      "suggested": False},
                     {"id": "s3g1p2", "text": "Learned indexing (31/08)", "issues": [],
                      "suggested": True}]}]},
             {"number": 6, "title": "Reflection and conclusion", "blank": "[Your own reflection]",
              "groups": []}]}


@pytest.fixture
def logbook(tmp_path):
    folder = tmp_path / "Automation Daily Log"
    folder.mkdir()
    return folder / "Logbook (Testing).docx"  # the logbook itself is never opened


def test_a_report_is_saved_as_a_new_dated_file_in_the_reports_folder(logbook):
    saved = save.save_report(DRAFT, logbook, PROFILE, TODAY)
    path = logbook.parent / "doc-agent reports" / "Weekly report Week 3 (saved 09-12-2026).docx"
    assert saved["path"] == str(path) and saved["sha256"] == save.file_hash(path)
    text = [p.text for p in Document(path).paragraphs]
    assert "3. Work done, month by month" in text and "August 2026" in text
    assert "Learned indexing (31/08) [from an approved suggestion]" in text
    assert "[Your own reflection]" in text


def test_a_report_never_overwrites_a_file(logbook):
    first = save.save_report(DRAFT, logbook, PROFILE, TODAY)
    second = save.save_report(DRAFT, logbook, PROFILE, TODAY)
    assert second["path"].endswith("Week 3 (saved 09-12-2026) (2).docx")
    assert save.file_hash(first["path"]) == first["sha256"]  # the first is untouched


def test_a_missing_logbook_folder_fails_plainly_and_creates_nothing(tmp_path):
    with pytest.raises(FileNotFoundError, match="logbook's folder does not exist"):
        save.save_report(DRAFT, tmp_path / "gone" / "Logbook.docx", PROFILE, TODAY)
    assert not (tmp_path / "gone").exists()


def test_a_name_that_would_leave_the_folder_is_refused(logbook):
    escaping = {**PROFILE, "file_name": "../{kind} {label} {saved}.docx"}
    with pytest.raises(ValueError, match="leave the reports folder"):
        save.save_report(DRAFT, logbook, escaping, TODAY)
    assert list(logbook.parent.glob("*.docx")) == []


def test_a_failed_write_removes_only_its_own_partial_file(logbook, monkeypatch):
    first = save.save_report(DRAFT, logbook, PROFILE, TODAY)

    def broken_save(self, file):
        file.write(b"partial")
        raise OSError("disk full")
    monkeypatch.setattr("docx.document.Document.save", broken_save)
    with pytest.raises(OSError, match="disk full"):
        save.save_report(DRAFT, logbook, PROFILE, TODAY)
    files = sorted(p.name for p in (logbook.parent / "doc-agent reports").iterdir())
    assert files == ["Weekly report Week 3 (saved 09-12-2026).docx"]
    assert save.file_hash(first["path"]) == first["sha256"]


def test_undo_removes_an_unchanged_report(logbook):
    saved = save.save_report(DRAFT, logbook, PROFILE, TODAY)
    save.remove_report(saved, logbook, PROFILE)
    assert not Path(saved["path"]).exists()


@pytest.mark.parametrize("change, why", [
    ("edited", "changed after it was saved"),
    ("unrecorded", "no report file was recorded"),
    ("outside", "not in the reports folder"),
])
def test_undo_leaves_the_file_when_it_is_not_safe(logbook, change, why):
    saved = save.save_report(DRAFT, logbook, PROFILE, TODAY)
    target = saved
    if change == "edited":
        with open(saved["path"], "ab") as file:
            file.write(b"your edit")
    elif change == "unrecorded":
        target = {"path": saved["path"]}
    else:
        outside = logbook.parent / "notes.docx"
        outside.write_bytes(b"x")
        target = {"path": str(outside), "sha256": save.file_hash(outside)}
    with pytest.raises(ValueError, match=why):
        save.remove_report(target, logbook, PROFILE)
    assert all(Path(p).exists() for p in (saved["path"], target["path"]))


def test_approval_saves_the_report_and_undo_removes_it(tmp_path, logbook, monkeypatch):
    monkeypatch.setattr(config, "LOGBOOK_PATH", logbook)
    store = Store(tmp_path / "agent.db")
    run = store.start_run("weekly report", "test", "fake")
    op_id = store.add_operation(run, "report", "Week 3", DRAFT, [])
    events = []
    record = lambda kind, data: events.append((kind, data))  # noqa: E731
    results = decide(store, run, [op_id], {}, record)
    op = store.operation(op_id)
    assert op["status"] == WRITTEN and results[0].endswith(op["after"]["path"])
    assert ("write", op["after"]) in [(k, d.get("after")) for k, d in events]
    assert Path(op["after"]["path"]).exists()

    message = undo(store, op_id, record)
    assert "report file was removed" in message and store.operation(op_id)["status"] == UNDONE
    assert not Path(op["after"]["path"]).exists()


def test_a_blocked_report_is_never_saved(tmp_path, logbook, monkeypatch):
    monkeypatch.setattr(config, "LOGBOOK_PATH", logbook)
    store = Store(tmp_path / "agent.db")
    run = store.start_run("weekly report", "test", "fake")
    op_id = store.add_operation(run, "report", "Week 3", DRAFT,
                                [{"text": "1 point(s) fail the citation check", "severity": "block"}])
    decide(store, run, [op_id], {}, lambda kind, data: None)
    assert not (logbook.parent / "doc-agent reports").exists()
