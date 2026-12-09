"""The low-level propose tools: Sheet rows, a month tab, logbook entries, week tables.
They only propose; nothing is written until the user approves."""

from datetime import date

from app.integrations import logbook_docx, sheets
from app.tools.common import (
    BLOCK, CONFLICT, NOT_WRITTEN, SHEET_TEXT_FIELDS, WARN, is_time, issue, parse_date,
)
from app.tools.proposals import save_proposal


def write_sheet_rows(rows):
    tabs = {tab["title"] for tab in sheets.list_tabs()}
    current = {}  # existing records per (year, month), read once
    proposals = []
    for row in rows:
        row = {**row, "origin": "write_sheet_rows"}  # set by code, whatever the model sent
        issues = []
        day = parse_date(row["date"])
        tab = sheets.tab_name(day.year, day.month)
        if row.get("mode") not in sheets.PROFILE["modes"]:
            issues.append(issue(f"Mode must be one of {sheets.PROFILE['modes']}", BLOCK))
        for field in ("clock_in", "clock_out", "break_time"):
            if not is_time(row.get(field)):
                issues.append(issue(f"{field} must be HH:MM", BLOCK))
        if day > date.today():
            issues.append(issue("date is in the future", WARN))
        if tab not in tabs:
            issues.append(issue(f"tab {tab} does not exist yet; create_month_tab must be approved too", WARN))
        else:
            key = (day.year, day.month)
            if key not in current:
                current[key] = {r["date"]: r for r in sheets.read_month(*key)}
            existing = current[key].get(day, {})
            if any(existing.get(field) for field in SHEET_TEXT_FIELDS):
                issues.append(issue("this day already has entries", CONFLICT))
        op = save_proposal("sheet_row", row["date"], row, issues)
        proposals.append({"operation": op, "row": row, "tab": tab, "issues": issues})
    return {"proposed": "write_sheet_rows", "changes": proposals, "status": NOT_WRITTEN}


def create_month_tab(year, month):
    title = sheets.tab_name(year, month)
    exists = title in {tab["title"] for tab in sheets.list_tabs()}
    issues = [issue(f"{title} already exists", BLOCK)] if exists else []
    op = save_proposal("month_tab", title, {"year": year, "month": month}, issues)
    return {"proposed": "create_month_tab", "operation": op, "tab": title,
            "issues": issues, "status": NOT_WRITTEN}


def write_logbook_entries(entries):
    doc = logbook_docx.open_logbook()
    weeks = len(logbook_docx.find_week_tables(doc))
    existing = {r["date"]: r for r in logbook_docx.read_logbook(doc)}
    proposals = []
    for entry in entries:
        issues = []
        day = parse_date(entry["date"])
        week = (day - logbook_docx.WEEK1_MONDAY).days // 7 + 1
        if day.weekday() >= 5:
            issues.append(issue("weekend work: an extra row will be added to this week's table", WARN))
        if week > weeks:
            issues.append(issue(f"Week {week} table does not exist yet; add_week_table must be approved too", WARN))
        elif existing.get(day, {}).get("activities"):
            issues.append(issue("this day already has an entry", CONFLICT))
        if day > date.today():
            issues.append(issue("date is in the future", WARN))
        op = save_proposal("logbook_entry", entry["date"], entry, issues)
        proposals.append({"operation": op, "entry": entry, "week": week, "issues": issues})
    return {"proposed": "write_logbook_entries", "changes": proposals, "status": NOT_WRITTEN}


def add_week_table(up_to_week):
    weeks = len(logbook_docx.find_week_tables(logbook_docx.open_logbook()))
    if up_to_week <= weeks:
        return {"proposed": "add_week_table", "weeks": [],
                "issues": [issue(f"Week {up_to_week} already exists", BLOCK)], "status": NOT_WRITTEN}
    new = []
    for week in range(weeks + 1, up_to_week + 1):  # one operation per week, in order
        header = logbook_docx.week_header(week)
        op = save_proposal("week_table", f"Week {week}", {"week": week, "header": header}, [])
        new.append({"operation": op, "week": week, "header": header})
    return {"proposed": "add_week_table", "weeks": new, "issues": [], "status": NOT_WRITTEN}
