"""Saves an approved report as a new .docx, and removes it again on undo.

Code chooses the folder ("doc-agent reports" next to the logbook) and a dated file
name; the model never chooses either. A report never overwrites a file: the file is
created exclusively, with " (2)", " (3)"... added if the name is taken. Undo removes
only a file this app recorded as created, still in that folder, and still unchanged
(its SHA-256 matches), so it never destroys the user's own edits.
"""

import hashlib
from datetime import date
from pathlib import Path

from docx import Document

from app.reports.citations import SUGGESTION_MARK

MAX_TRIES = 100  # " (2)" to " (100)"; more reports of one period on one day is a mistake


def report_folder(logbook_path, profile):
    """The reports folder next to the logbook. Creates only that folder itself; fails
    plainly if the logbook's own folder is missing."""
    parent = Path(logbook_path).parent
    if not parent.is_dir():
        raise FileNotFoundError(f"the logbook's folder does not exist: {parent}")
    folder = parent / profile["folder_name"]
    folder.mkdir(exist_ok=True)
    return folder


def inside(folder, path):
    """True only if path resolves to a file directly inside folder."""
    return Path(path).resolve().parent == Path(folder).resolve()


def file_hash(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def build_document(draft):
    """The report as a python-docx Document: sections as headings, points as bullets."""
    doc = Document()
    doc.add_heading(f"{draft['kind'].capitalize()} report: {draft['label']}", level=0)
    start, end = (date.fromisoformat(draft[k]) for k in ("start", "end"))
    doc.add_paragraph(f"Period: {start:%d/%m/%Y} to {end:%d/%m/%Y}")
    for section in draft["sections"]:
        doc.add_heading(f"{section['number']}. {section['title']}", level=1)
        for group in section["groups"]:
            if group["heading"]:
                doc.add_heading(group["heading"], level=2)
            for point in group["points"]:
                mark = f" [{SUGGESTION_MARK}]" if point.get("suggested") else ""
                doc.add_paragraph(point["text"] + mark, style="List Bullet")
        if section["blank"]:
            doc.add_paragraph().add_run(section["blank"]).italic = True
    return doc


def file_names(draft, profile, today):
    base = profile["file_name"].format(kind=draft["kind"].capitalize(), label=draft["label"],
                                       saved=f"{today:%d-%m-%Y}")
    stem, suffix = base[:-5], base[-5:]  # ".docx"
    yield base
    for n in range(2, MAX_TRIES + 1):
        yield f"{stem} ({n}){suffix}"


def save_report(draft, logbook_path, profile, today=None):
    """Write the report as a new file. Returns {"path", "sha256"}. Never overwrites."""
    folder = report_folder(logbook_path, profile)
    doc = build_document(draft)
    for name in file_names(draft, profile, today or date.today()):
        path = folder / name
        if not inside(folder, path):
            raise ValueError(f"the report name would leave the reports folder: {name}")
        try:
            file = open(path, "xb")  # exclusive: fails if the name exists
        except FileExistsError:
            continue
        try:
            with file:
                doc.save(file)
        except BaseException:
            path.unlink(missing_ok=True)  # only the file this call created
            raise
        return {"path": str(path), "sha256": file_hash(path)}
    raise FileExistsError(f"{MAX_TRIES} reports with this name already exist in {folder}")


def remove_report(saved, logbook_path, profile):
    """Undo a saved report: remove the file only if this app recorded creating it, it
    is still in the reports folder, and it is unchanged. Raises ValueError with a plain
    reason otherwise, leaving the file in place."""
    if not saved or not saved.get("path") or not saved.get("sha256"):
        raise ValueError("no report file was recorded as created, so nothing is removed")
    path = Path(saved["path"])
    folder = Path(logbook_path).parent / profile["folder_name"]
    if not inside(folder, path):
        raise ValueError("the recorded file is not in the reports folder, so it was left in place")
    if not path.is_file():
        raise ValueError("the report file is no longer there")
    if file_hash(path) != saved["sha256"]:
        raise ValueError("the report was changed after it was saved, so it was left in place")
    path.unlink()
    return str(path)
