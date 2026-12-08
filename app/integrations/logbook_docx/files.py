"""The logbook file on disk: open it, check it can be written, save it safely, back it up."""

import os
import re
import shutil
from datetime import datetime

from docx import Document

from app import config


def open_logbook():
    """Open the logbook file set in LOGBOOK_PATH."""
    return Document(config.LOGBOOK_PATH)


def check_writable():
    """Raise PermissionError if the logbook can't be saved or is open in Word.

    Word does not always lock the file, and saving it later overwrites what the
    app wrote, so Word's owner file ("~$...") counts as open too. Opens the file
    for writing and closes it at once; nothing in it changes.
    """
    if word_owner_files():
        raise PermissionError(13, "open in Word", str(config.LOGBOOK_PATH))
    with open(config.LOGBOOK_PATH, "r+b"):
        pass


def save(doc):
    """Save the logbook safely: write a temporary file next to it, then swap it in
    with one step (os.replace). The logbook is always either the old version or the
    new one, never half of each. If anything fails, the temporary file is removed,
    the logbook is unchanged, and the error is raised as usual."""
    path = config.LOGBOOK_PATH
    temp = path.with_name(f".{path.stem}.saving{path.suffix}")  # never "~$...": that is Word's
    try:
        doc.save(temp)
        os.replace(temp, path)  # fails if Word has the file open
    finally:
        if temp.exists():
            temp.unlink()


# Before the first logbook change of each approval or undo, a copy goes into this
# folder next to the logbook (outside the repo); only the newest copies are kept.
BACKUP_FOLDER = "doc-agent backups"
KEEP_BACKUPS = 30


def backup():
    """Copy the logbook into the backups folder, named "<logbook name> <date time>",
    and delete this logbook's older copies beyond KEEP_BACKUPS. Returns the copy's
    file name. Copies of another logbook (testing / real) are never deleted here."""
    path = config.LOGBOOK_PATH
    folder = path.parent / BACKUP_FOLDER
    folder.mkdir(exist_ok=True)
    copy = folder / f"{path.stem} {datetime.now():%Y-%m-%d %H%M%S %f}{path.suffix}"
    shutil.copy2(path, copy)
    mine = re.compile(rf"{re.escape(path.stem)} \d{{4}}-\d{{2}}-\d{{2}} \d{{6}} \d{{6}}"
                      rf"{re.escape(path.suffix)}")
    copies = sorted(p for p in folder.iterdir() if mine.fullmatch(p.name))  # oldest first
    for old in copies[:-KEEP_BACKUPS]:
        old.unlink()
    return copy.name


def word_owner_files():
    """Word's hidden owner files next to the logbook ("~$..."): Word has it open."""
    name = config.LOGBOOK_PATH.name
    folder = config.LOGBOOK_PATH.parent
    return [p for p in (folder / f"~${name[2:]}", folder / f"~${name}") if p.exists()]
