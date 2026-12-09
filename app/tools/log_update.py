"""The log_update command: the user's notes in, a Sheet row and a logbook entry proposed per day."""

from datetime import date

from app.errors import explain
from app.integrations import logbook_docx, sheets
from app.llm.draft import draft_log_update
from app.tools.common import (
    BLOCK, CONFLICT, NOT_WRITTEN, SHEET_TEXT_FIELDS, WARN, issue, parse_date,
)
from app.tools.proposals import (
    context_llm, propose_month_tab, propose_week_tables, save_proposal)
from app.validation.checks import check_draft_against_notes, date_in_notes, leave_wording


def log_update(notes):
    today = date.today()
    drafts = draft_log_update(notes, today, context_llm())
    logbook = {r["date"]: r for r in logbook_docx.read_logbook()}
    months = {}
    new_tabs = {}  # (year, month) -> the month_tab operation proposed for it
    tabs = None  # the Sheet's tab titles, read once when first needed
    summary = []
    skipped = []
    for draft in drafts:
        day = parse_date(draft["date"])
        leave = leave_wording(draft["mode"]) if day.weekday() < 5 else None
        if leave or not draft["tasks"]:
            # Suggestions only on a day with tasks: drop them on leave or empty days
            for field in draft["suggested"]:
                draft[field] = ""
            draft["suggested"] = []
        has_text = draft["activities"] or any(draft[f] for f in SHEET_TEXT_FIELDS)
        has_values = any(draft[f] for f in ("mode", "clock_in", "clock_out", "break_time"))
        if not has_text and not has_values:
            # Code decides, not the LLM: no tasks, Mode or times means nothing to propose
            skipped.append({"date": draft["date"], "reason": "the notes give no tasks, Mode "
                            "or times for this date, so nothing was proposed"})
            continue
        found = check_draft_against_notes(draft["source_notes"] or notes, draft)
        drafted = [issue(f["what"], WARN) for f in found]
        if day > today:
            drafted.append(issue("date is in the future", WARN))
        if not date_in_notes(day, notes, today):
            drafted.append(issue(f"{draft['date']} is not a date in your notes (day and month "
                                 "swapped?): check the date", BLOCK))

        # --- Sheet row: text from the draft; times and Mode only if the notes gave them ---
        key = (day.year, day.month)
        if key not in months:
            try:
                if tabs is None:
                    tabs = {tab["title"] for tab in sheets.list_tabs()}
                if sheets.tab_name(*key) not in tabs:  # a new month: propose its tab (P1f)
                    new_tabs[key] = propose_month_tab(*key)
                    months[key] = {}
                else:
                    months[key] = {r["date"]: r for r in sheets.read_month(*key)}
            except Exception as error:
                months[key] = error
        sheet_issues = list(drafted)
        source = draft["source_notes"] or notes
        row = {"date": draft["date"], "source": source, "origin": "log_update"}
        for field in ("tasks", "challenges", "learnings", "next_steps"):
            if draft[field]:
                row[field] = draft[field]
        for field in ("mode", "clock_in", "clock_out", "break_time"):
            if draft[field]:
                row[field] = draft[field]
        if key in new_tabs:
            sheet_issues.append(issue(f"{sheets.tab_name(*key)} does not exist yet; it is "
                                      f"proposed too (#{new_tabs[key]})", WARN))
        if isinstance(months[key], Exception):
            sheet_issues.append(issue(f"{sheets.tab_name(*key)} cannot be read: "
                                      f"{explain(months[key])}", BLOCK))
            existing = {}
        else:
            existing = months[key].get(day, {})
            if any(existing.get(f) for f in SHEET_TEXT_FIELDS):
                sheet_issues.append(issue("this day already has entries", CONFLICT))
            if "mode" not in row and existing.get("mode") in ("", sheets.WEEKEND_MODE):
                sheet_issues.append(issue(
                    f"Mode is '{existing.get('mode') or 'empty'}' and the notes do not say "
                    "WFO/WFH: tell me the Mode", WARN))
            if "clock_in" not in row and existing.get("clock_in") in ("", "00:00:00"):
                sheet_issues.append(issue("no clock-in time in the Sheet or the notes: tell me "
                                          "the times", WARN))
        if draft["suggested"]:
            row["suggested"] = draft["suggested"]
            sheet_issues.append(issue("Suggested, not in your notes: " + ", ".join(
                draft["suggested"]) + " (untick on the card to leave out)", WARN))
        left_out = [f for f in draft["missing"]
                    if f in SHEET_TEXT_FIELDS + ["mode"] and f not in draft["suggested"]]
        if left_out:
            sheet_issues.append(issue("not in the notes, left as is: " + ", ".join(left_out), WARN))
        sheet_op = save_proposal("sheet_row", draft["date"], row, sheet_issues)

        # --- Logbook entry (plus any missing week tables) ---
        if draft["activities"]:
            entry = {"date": draft["date"], "activities": draft["activities"], "source": source}
        elif leave:  # a leave / holiday day: the profile's plain wording, as sync writes it
            entry = {"date": draft["date"], "activities": [leave], "bullets": False, "source": source}
        else:
            entry = None  # e.g. only times or Mode WFO given: nothing to say in the logbook
        log_issues = list(drafted)
        week_ops, log_op = [], None
        if entry:
            week = (day - logbook_docx.WEEK1_MONDAY).days // 7 + 1
            week_ops = propose_week_tables(week)
            if day.weekday() >= 5:
                log_issues.append(issue("weekend work: an extra row will be added to this "
                                        "week's table", WARN))
            if logbook.get(day, {}).get("activities"):
                log_issues.append(issue("this day already has an entry", CONFLICT))
            log_op = save_proposal("logbook_entry", draft["date"], entry, log_issues)

        summary.append({"date": draft["date"], "sheet_operation": sheet_op,
                        "logbook_operation": log_op, "week_table_operations": week_ops,
                        "missing": draft["missing"],
                        "issues": [i["text"] for i in sheet_issues + log_issues]})
    result = {"proposed": "log_update", "days": summary, "status": NOT_WRITTEN}
    if skipped:
        result["not_proposed"] = skipped
    return result
