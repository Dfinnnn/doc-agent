"""The low-level propose tools: a month tab and week tables (no free text, so no fact to check).
They only propose; nothing is written until the user approves."""

from app.integrations import logbook_docx, sheets
from app.tools.common import (
    BLOCK, NOT_WRITTEN, issue,
)
from app.tools.proposals import save_proposal


def create_month_tab(year, month):
    title = sheets.tab_name(year, month)
    exists = title in {tab["title"] for tab in sheets.list_tabs()}
    issues = [issue(f"{title} already exists", BLOCK)] if exists else []
    op = save_proposal("month_tab", title, {"year": year, "month": month}, issues)
    return {"proposed": "create_month_tab", "operation": op, "tab": title,
            "issues": issues, "status": NOT_WRITTEN}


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
