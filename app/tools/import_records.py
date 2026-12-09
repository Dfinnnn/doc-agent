"""import_records: one time, propose every past Sheet day as a record (Part 22).
Only proposes; nothing is saved until the user approves, and the documents are never written."""

from datetime import date

from app import config
from app.integrations import sheets
from app.store import records
from app.tools.common import (
    BLOCK, DATE_FORMAT, NOT_WRITTEN, SHEET_TEXT_FIELDS, issue, months_between, parse_date,
)
from app.tools.proposals import CONTEXT, save_proposal

IMPORT_FIELDS = ["mode", "clock_in", "clock_out", "break_time"] + SHEET_TEXT_FIELDS


def import_records():
    store = CONTEXT["store"]
    first = date.fromisoformat(config.WORKSHEET["first_day"])
    today = date.today()
    proposed, skipped, empty, already = [], [], 0, 0
    for year, month in months_between(first, today):
        tab = sheets.tab_name(year, month)
        try:
            rows = sheets.read_month_rows(year, month)  # each month tab read once
        except Exception as error:
            skipped.append({"where": tab, "reason": f"cannot be read: {error}"})
            continue
        for row in rows:
            values = {field: str(row.get(field, "")).strip() for field in IMPORT_FIELDS}
            if not any(values.values()):
                empty += 1
                continue
            where = f"{tab} row {row['row']}"
            try:
                day = parse_date(str(row["date"]).strip())  # never guessed
            except ValueError:
                reason = f"date cell '{row['date']}' is not dd/mm/yyyy" if row["date"] else "no date"
                skipped.append({"where": where, "reason": reason})
                continue
            if day > today:
                continue  # only the past is imported
            if store is not None and records.current(store.conn, day.isoformat()):
                already += 1
                continue
            issues = []
            if values["mode"] and values["mode"] not in config.WORKSHEET["modes"]:
                issues.append(issue(f"Mode '{values['mode']}' is not one of "
                                    f"{config.WORKSHEET['modes']}; fix it in the Sheet first", BLOCK))
            op = save_proposal("record", f"{day:{DATE_FORMAT}}",
                               {"day": day.isoformat(), "sheet_row": where, **values}, issues)
            proposed.append(op)
    return {"proposed": "import_records", "days": len(proposed), "operations": proposed,
            "already_have_a_record": already, "empty_days": empty,
            "skipped": skipped, "status": NOT_WRITTEN}
