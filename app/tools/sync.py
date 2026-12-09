"""The sync command: Sheet days the logbook does not have yet, rewritten in logbook style and proposed."""

from datetime import date

from app.errors import explain
from app.integrations import logbook_docx, sheets
from app.llm.draft import draft_sync
from app.tools.common import DATE_FORMAT, NOT_WRITTEN, WARN, issue, months_between, parse_date
from app.tools.proposals import context_llm, propose_week_tables, save_proposal
from app.validation.checks import FIRST_DAY, check_draft_against_notes, leave_wording


SYNC_BATCH = 8  # days per LLM call when rewriting for the logbook


def sync(date_from=None, date_to=None):
    """Sheet (master) -> logbook: every day the Sheet has but the logbook does not."""
    today = date.today()
    start = parse_date(date_from) if date_from else FIRST_DAY
    end = min(parse_date(date_to), today) if date_to else today
    logbook = {r["date"]: r for r in logbook_docx.read_logbook()}

    to_rewrite, plain, skipped, not_synced = [], [], [], []
    for year, month in months_between(start, end):
        try:
            records = sheets.read_month(year, month)
        except Exception as error:
            skipped.append(f"{sheets.tab_name(year, month)}: {explain(error)}")
            continue
        for r in records:
            day = r["date"]
            if not (max(start, FIRST_DAY) <= day <= end):
                continue
            if logbook.get(day, {}).get("activities"):
                not_synced.append(f"{day:{DATE_FORMAT}}: already in the logbook")
                continue
            wording = leave_wording(r["mode"]) if day.weekday() < 5 else None
            if wording:
                plain.append((day, wording))
            elif r["tasks"]:
                to_rewrite.append({"date": f"{day:{DATE_FORMAT}}", "tasks": r["tasks"]})
            elif day.weekday() < 5:
                not_synced.append(f"{day:{DATE_FORMAT}}: no tasks in the work log yet")

    # Each batch is its own model call: one that fails loses only its own days (A4).
    # The gateway has already logged the failed call.
    rewritten, failed = {}, set()
    for i in range(0, len(to_rewrite), SYNC_BATCH):
        batch = to_rewrite[i:i + SYNC_BATCH]
        try:
            rewritten.update(draft_sync(batch, context_llm()))
        except Exception as error:
            days = [item["date"] for item in batch]
            failed.update(days)
            skipped.append(f"{', '.join(days)}: not rewritten, the model call failed "
                           f"({explain(error)}); sync these days again")

    proposed = []
    if to_rewrite or plain:
        last = max([parse_date(d["date"]) for d in to_rewrite] + [d for d, _ in plain])
        propose_week_tables(logbook_docx.week_of(last))
    for day, wording in plain:
        proposed.append(save_proposal("logbook_entry", f"{day:{DATE_FORMAT}}",
                                      {"date": f"{day:{DATE_FORMAT}}", "activities": [wording],
                                       "bullets": False}, []))
    for item in to_rewrite:
        if item["date"] in failed:
            continue  # already listed with its batch's reason
        activities = rewritten.get(item["date"])
        if not activities:
            skipped.append(f"{item['date']}: the rewrite failed, try syncing this day again")
            continue
        issues = []
        day = parse_date(item["date"])
        if day.weekday() >= 5:
            issues.append(issue("weekend work: an extra row will be added to this week's table", WARN))
        draft = {"tasks": "", "challenges": "", "learnings": "", "next_steps": "",
                 "activities": activities}
        issues += [issue(f["what"], WARN) for f in check_draft_against_notes(item["tasks"], draft)]
        task_lines = [line for line in item["tasks"].splitlines() if line.strip()]
        if len(activities) < len(task_lines):
            issues.append(issue(f"the Sheet has {len(task_lines)} tasks but the rewrite has "
                                f"{len(activities)}", WARN))
        proposed.append(save_proposal("logbook_entry", item["date"],
                                      {"date": item["date"], "activities": activities,
                                       "source": item["tasks"]}, issues))
    return {"proposed": "sync", "logbook_entries": len(proposed), "skipped": skipped,
            "not_synced": not_synced, "status": NOT_WRITTEN if proposed else "nothing to sync"}
