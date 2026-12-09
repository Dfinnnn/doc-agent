"""Undo: puts a written change back to its old value, if the document still holds
exactly what was written."""

from app.agent.approval.operations import current_value, day_of
from app.agent.approval.writing import apply_setting, backup_logbook, changes_logbook
from app import config
from app.errors import explain, raw
from app.integrations import logbook_docx, sheets
from app.reports import profile as report_profile
from app.reports.save import remove_report
from app.store import records
from app.store.db import CHECKED, INTERRUPTED, MISMATCH, UNDONE, WRITTEN


def mark_checked(store, op_id, record):
    """The user checked an interrupted change by hand: mark it "checked". Touches no
    document and no record; only interrupted changes can be checked off."""
    op = store.operation(op_id)
    if op is None:
        return f"There is no operation #{op_id}."
    if op["status"] != INTERRUPTED:
        return f"#{op_id} is '{op['status']}', not interrupted, so there is nothing to check off."
    store.update_operation(op_id, CHECKED)
    record("checked", {"operation": op_id})
    return f"#{op_id} marked as checked by you. Nothing was written or undone."


def undo(store, op_id, record, backups=None):
    """Put an operation's before value back. Returns a message for the user.
    backups: a dict shared by all the undos of one command, so the logbook is
    backed up once, before the first change (see backup_logbook)."""
    backups = {} if backups is None else backups
    op = store.operation(op_id)
    if op is None:
        return f"There is no operation #{op_id}."
    if op["status"] == INTERRUPTED:
        return (f"#{op_id} was interrupted while writing, so it is not undone: check this "
                f"one in the document first, then say 'checked #{op_id}'.")
    if op["status"] not in (WRITTEN, MISMATCH):
        return f"#{op_id} is '{op['status']}', not written, so there is nothing to undo."
    if op["kind"] in ("month_tab", "week_table"):
        return f"#{op_id} added structure ({op['target']}); remove it by hand if needed."
    if op["kind"] == "setting":
        p = op["proposal"]
        if logbook_docx.get_setting(p["setting"]) != p["new"]:
            return f"#{op_id} was changed again later, so it is not undone."
        try:
            if changes_logbook(op):
                backup_logbook(backups, record)
            apply_setting(p["setting"], p["new"], p["old"], p["apply_to"])
        except Exception as error:
            record("undo_failed", {"operation": op_id, "error": raw(error)})
            return f"Undo of #{op_id} FAILED, nothing confirmed: {explain(error)}"
        store.update_operation(op_id, UNDONE)
        record("undo", {"operation": op_id, "restored": p["old"]})
        return f"#{op_id} undone: {p['setting']} is back to {p['old']}."

    if op["kind"] == "report":  # a file this app created: removed only if unchanged
        try:
            removed = remove_report(op["after"], config.LOGBOOK_PATH, report_profile.load())
        except Exception as error:
            record("undo_failed", {"operation": op_id, "error": raw(error)})
            return f"#{op_id} is not undone: {explain(error)}"
        store.update_operation(op_id, UNDONE)
        record("undo", {"operation": op_id, "removed": removed})
        return f"#{op_id} undone: the report file was removed."

    if op["kind"] == "record":  # an imported day: only the record store changes
        saved = records.saved_by(store.conn, op_id)
        try:
            if saved is None:
                raise ValueError("no saved record version is linked to it")
            version = records.undo_version(store.conn, saved["id"], op_id)
        except Exception as error:
            record("undo_failed", {"operation": op_id, "error": raw(error)})
            return f"#{op_id} is not undone: {explain(error)}"
        store.update_operation(op_id, UNDONE)
        record("record_restored", {"operation": op_id, "version": version})
        return f"#{op_id} undone: the imported record for {op['target']} is removed."

    # Safety: only undo if the document still holds exactly what we wrote
    now = current_value(op)
    if now != op["after"]:
        return (f"#{op_id} was changed after it was written, so it is not undone "
                f"(it would overwrite the newer edit).")

    # The day's record goes back too; check it can before touching the document
    saved = records.saved_by(store.conn, op_id) if op["kind"] == "sheet_row" else None
    if saved and not records.is_current(store.conn, saved["id"]):
        return (f"#{op_id} is not undone: the day's record was changed after it "
                f"(undo the newer change first).")

    before, day = op["before"], day_of(op)
    try:
        if op["kind"] == "sheet_row":
            sheets.write_day(day, **before, overwrite=True)
        else:
            backup_logbook(backups, record)
            logbook_docx.restore_entry(day, before["date_text"], before["activities"])
        restored = current_value(op)
    except Exception as error:
        record("undo_failed", {"operation": op_id, "error": raw(error)})
        return f"Undo of #{op_id} FAILED, nothing confirmed: {explain(error)}"
    if restored != before:
        record("undo_failed", {"operation": op_id, "now": restored, "expected": before})
        return f"Undo of #{op_id} ran, but the result does not match the old value. Please check it."
    store.update_operation(op_id, UNDONE)
    record("undo", {"operation": op_id, "restored": before})
    message = f"#{op_id} undone: {op['target']} is back to its old value."
    if op["status"] == MISMATCH:
        message = (f"#{op_id} undone (undoing a change that read back differently): "
                   f"{op['target']} is back to its old value.")
    if saved:
        try:
            version = records.undo_version(store.conn, saved["id"], op_id)
            record("record_restored", {"operation": op_id, "version": version})
        except Exception as error:  # the document is back; the record is not
            record("record_restore_failed", {"operation": op_id, "error": raw(error)})
            message += f" But the day's record was NOT put back: {explain(error)}"
    return message
