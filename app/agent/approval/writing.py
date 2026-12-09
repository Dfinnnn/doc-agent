"""Writes one approved change to its document, and makes the logbook backup first.
Only decision.py and undo.py call this, after the user approved."""

from app.agent.approval.operations import SHEET_FIELDS, SHEET_TEXT_FIELDS, current_value, day_of
from app import config
from app.integrations import logbook_docx, sheets
from app.reports import profile as report_profile
from app.reports.save import save_report


def apply_setting(setting, old, new, apply_to):
    """Change a logbook setting; with apply_to="all", also reformat existing entries.
    Returns (before, after)."""
    logbook_docx.set_setting(setting, new)
    reformatted = 0
    if apply_to == "all":
        wording = {old: new} if setting.endswith("_wording") else None
        reformatted = logbook_docx.reformat_entries(replace_wording=wording)
    return {"value": old}, {"value": new, "reformatted": reformatted}


def merge_text(old, new):
    """Append: keep the old text and add the new on a new line."""
    return f"{old}\n{new}" if old and new else (old or new)


def execute(op, choice):
    """Write one operation. choice is "write", "overwrite" or "append".
    Returns (before, after). Raises on failure."""
    proposal = op["proposal"]
    if op["kind"] == "report":  # a new file; code picks its folder and name
        return None, save_report(proposal, config.LOGBOOK_PATH, report_profile.load())

    if op["kind"] == "month_tab":
        sheets.create_month_tab(proposal["year"], proposal["month"])
        return None, {"tab": op["target"]}

    if op["kind"] == "setting":
        return apply_setting(proposal["setting"], proposal["old"], proposal["new"],
                             proposal["apply_to"])

    if op["kind"] == "week_table":
        logbook_docx.add_week_table(expected=proposal["week"])  # checks before saving
        return None, {"header": proposal["header"]}

    before = current_value(op)
    day = day_of(op)
    if op["kind"] == "sheet_row":
        # A field missing from the proposal is None: write_day keeps what is there
        values = {field: proposal.get(field) for field in SHEET_FIELDS}
        if choice == "append":
            for field in SHEET_TEXT_FIELDS:
                if values[field] is not None:
                    values[field] = merge_text(before[field], values[field])
        sheets.write_day(day, **values, overwrite=choice in ("overwrite", "append"))
    else:  # logbook_entry
        activities = list(proposal["activities"])
        if choice == "append":
            old = [line.lstrip("•").strip() for line in before["activities"].splitlines()]
            activities = [a for a in old if a] + activities
        logbook_docx.write_entry(day, activities, overwrite=choice in ("overwrite", "append"),
                                 bullets=proposal.get("bullets", True))
    return before, current_value(op)  # read back what is really there now


def changes_logbook(op):
    """True if writing (or undoing) this operation saves the .docx."""
    return (op["kind"] in ("logbook_entry", "week_table")
            or (op["kind"] == "setting" and op["proposal"].get("apply_to") == "all"))


def backup_logbook(backups, record):
    """Copy the logbook once, before the first logbook change of one approval or one
    undo command (backups is a dict shared by them), and note it in the activity log.
    Raises if the copy fails, so nothing is written without a backup."""
    if "file" not in backups:
        backups["file"] = logbook_docx.backup()
        record("backup", {"file": backups["file"]})
