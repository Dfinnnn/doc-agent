"""The logbook is saved safely (a temporary file, then one swap) and backed up first.
Each test uses a small .docx in pytest's own temporary folder; no logbook is touched."""

import pytest
from docx import Document

from app.integrations.logbook_docx import files as lb  # save and backup live in files.py


@pytest.fixture
def logbook(tmp_path, monkeypatch):
    """A small logbook file holding one paragraph, "old"."""
    path = tmp_path / "log (Testing).docx"
    doc = Document()
    doc.add_paragraph("old")
    doc.save(path)
    monkeypatch.setattr(lb.config, "LOGBOOK_PATH", path)
    return path


def texts(path):
    return [p.text for p in Document(path).paragraphs]


def files_in(folder):
    return sorted(p.name for p in folder.iterdir())


# ---- safe save ----

def test_save_replaces_the_logbook_and_leaves_no_temporary_file(logbook):
    doc = Document(logbook)
    doc.add_paragraph("new")
    lb.save(doc)
    assert texts(logbook) == ["old", "new"]
    assert files_in(logbook.parent) == [logbook.name]


def test_a_save_that_stops_halfway_leaves_the_logbook_as_it_was(logbook, monkeypatch):
    before = logbook.read_bytes()
    doc = Document(logbook)

    def stops_halfway(target):
        target.write_bytes(b"half a file")
        raise OSError("disk full")
    monkeypatch.setattr(doc, "save", stops_halfway)
    with pytest.raises(OSError, match="disk full"):
        lb.save(doc)
    assert logbook.read_bytes() == before
    assert files_in(logbook.parent) == [logbook.name]  # the half file is gone


def test_a_swap_refused_by_word_leaves_the_logbook_as_it_was(logbook, monkeypatch):
    before = logbook.read_bytes()

    def refused(source, target):
        raise PermissionError(13, "Permission denied", str(target))
    monkeypatch.setattr(lb.os, "replace", refused)
    doc = Document(logbook)
    doc.add_paragraph("new")
    with pytest.raises(PermissionError):
        lb.save(doc)
    assert logbook.read_bytes() == before
    assert files_in(logbook.parent) == [logbook.name]


# ---- backups ----

def test_backup_copies_the_logbook_into_its_folder(logbook):
    name = lb.backup()
    copy = logbook.parent / lb.BACKUP_FOLDER / name
    assert copy.read_bytes() == logbook.read_bytes()
    assert name.startswith("log (Testing) ") and name.endswith(".docx")


def test_only_the_newest_backups_of_this_logbook_are_kept(logbook, monkeypatch):
    monkeypatch.setattr(lb, "KEEP_BACKUPS", 3)
    folder = logbook.parent / lb.BACKUP_FOLDER
    folder.mkdir()
    older = [folder / f"log (Testing) 2026-11-0{d} 120000 000000.docx" for d in range(1, 6)]
    other = folder / "log 2026-11-01 120000 000000.docx"  # another logbook's copy (the real one)
    for path in older + [other]:
        path.write_bytes(b"x")
    new = lb.backup()
    assert files_in(folder) == sorted([older[3].name, older[4].name, new, other.name])
