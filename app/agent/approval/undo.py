"""Undo: puts a written change back to its old value, if the document still holds
exactly what was written."""

from app.agent.approval.operations import current_value, day_of
from app.agent.approval.writing import apply_setting, backup_logbook, changes_logbook
from app.errors import explain, raw
from app.integrations import logbook_docx, sheets
from app.store.db import UNDONE, WRITTEN


def undo(store, op_id, record, backups=None):
    """Put an operation's before value back. Returns a message for the user.
    backups: a dict shared by all the undos of one command, so the logbook is
    backed up once, before the first change (see backup_logbook)."""
    backups = {} if backups is None else backups
    op = store.operation(op_id)
    if op is None:
        return f"There is no operation #{op_id}."
    if op["status"] != WRITTEN:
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

    # Safety: only undo if the document still holds exactly what we wrote
    now = current_value(op)
    if now != op["after"]:
        return (f"#{op_id} was changed after it was written, so it is not undone "
                f"(it would overwrite the newer edit).")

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
    return f"#{op_id} undone: {op['target']} is back to its old value."
