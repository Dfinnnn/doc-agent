"""The refine_entry command: rewrite existing entries as the user asks; the old text is kept for undo."""

from datetime import timedelta

from app.integrations import logbook_docx, sheets
from app.llm.draft import refine_text
from app.tools.common import (
    DATE_FORMAT, NOT_WRITTEN, SHEET_TEXT_FIELDS, WARN, issue, parse_date, parse_range,
)
from app.tools.proposals import context_llm, save_proposal
from app.validation.checks import check_draft_against_notes


def refine_entry(document, day, instruction, day_to=None):
    """Rewrite existing entries for a date or a range, following the user's instruction
    (old values kept for undo)."""
    if day_to:
        start, end = parse_range(day, day_to)
        results = [refine_one_entry(document, start + timedelta(days=i), instruction)
                   for i in range((end - start).days + 1)]
        done = [r for r in results if "operation" in r]
        return {"proposed": "refine", "operations": [r["operation"] for r in done],
                "not_refined": [r["error"] for r in results if "error" in r],
                "status": NOT_WRITTEN if done else "nothing to refine"}
    return refine_one_entry(document, parse_date(day), instruction)


def refine_one_entry(document, target, instruction):
    day = f"{target:{DATE_FORMAT}}"
    if document == "sheet":
        records = {r["date"]: r for r in sheets.read_month(target.year, target.month)}
        record = records.get(target, {})
        fields = {f: record[f] for f in SHEET_TEXT_FIELDS if record.get(f)}
        kind = "sheet_row"
    elif document == "logbook":
        record = next((r for r in logbook_docx.read_logbook() if r["date"] == target), {})
        lines = [line.lstrip(logbook_docx.BULLET).strip()
                 for line in record.get("activities", "").splitlines() if line.strip()]
        fields = {"activities": lines} if lines else {}
        kind = "logbook_entry"
    else:
        raise ValueError("document must be 'sheet' or 'logbook'")
    if not fields:
        return {"error": f"{day} has no {document} entry to refine"}

    facts = "\n".join(v if isinstance(v, str) else "\n".join(v) for v in fields.values())
    new, changes = refine_text(fields, facts, instruction, context_llm())
    draft = {"tasks": "", "challenges": "", "learnings": "", "next_steps": "", "activities": []}
    found = check_draft_against_notes(f"{facts}\n{instruction}", {**draft, **new})
    issues = [issue("replaces the current entry; the old text is saved for undo", WARN)]
    issues += [issue(f["what"], WARN) for f in found]
    op = save_proposal(kind, f"{target:{DATE_FORMAT}}",
                       {"date": f"{target:{DATE_FORMAT}}", **new, "source": facts,
                        "overwrite": True, "origin": "refine"}, issues)
    return {"proposed": "refine", "operation": op, "changes": changes, "status": NOT_WRITTEN}
