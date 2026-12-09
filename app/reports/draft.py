"""Drafts a report from the app's records: the model writes the points, code decides
everything else (sections, blanks, which records are sent, and the citation check).

Only the records inside the report's period are sent (rule R16). Section 3 is drafted
one month at a time, so each prompt stays small and the citations stay close to their
records. Sections whose facts are not in the records are labelled blanks, never drafted.
"""

import calendar
import json

from app.reports import citations, period as periods
from app.reports.profile import sections_for

STEP = "draft_report"

SYSTEM_PROMPT = """You write one section of an intern's report from their daily records.

Reply with JSON only: {"points": ["...", "..."]}.

Rules:
- Use only facts in the records given. Rewording is allowed; new facts are not.
- Never add anything from your own knowledge: no company facts, tools, results or names
  that the records do not contain.
- Each point is one or two plain sentences, without "I" or "we", and ends with the dates
  it comes from in brackets, as dd/mm, e.g. "(02/10, 05/10)". Cite only dates from the
  records given.
- Group related days into one point; do not list every day separately.
- If the records give nothing for this section, reply {"points": []}."""


def compact(record, fields):
    """What the model sees of one record: its date and the section's fields only."""
    day = record["day"]
    out = {"date": f"{day[8:10]}/{day[5:7]}"}
    for name in fields:
        items = [{"text": i["text"], **({"project": i["project"]} if i.get("project") else {})}
                 for i in record.get(name, [])]
        if items:
            out[name] = items
    return out


def ask_points(llm, section, label, recs, profile):
    """One model call through the gateway: the points for one section (or one month)."""
    if not recs:
        return []
    user = json.dumps({"section": section["title"], "period": label,
                       "max_points": profile["max_points_per_section"],
                       "max_words_per_point": profile["max_words_per_point"],
                       "records": [compact(r, section["fields"]) for r in recs]},
                      ensure_ascii=False)
    data = llm.chat_json(SYSTEM_PROMPT, user, step=STEP)
    points = data.get("points") if isinstance(data, dict) else None
    if not isinstance(points, list) or not all(isinstance(p, str) for p in points):
        raise ValueError(f"The draft for '{section['title']}' did not come back as a list of points")
    return [{"text": p.strip()} for p in points if p.strip()]


def by_month(recs):
    """Records grouped by month, in order: [(heading, records)]."""
    groups = {}
    for r in recs:
        groups.setdefault(r["day"][:7], []).append(r)
    return [(f"{calendar.month_name[int(key[5:])]} {key[:4]}", rows)
            for key, rows in sorted(groups.items())]


def draft_report(conn, llm, period, profile):
    """Draft a report for the period. Returns (draft, issues): the draft holds each
    section's points with their own issues; issues are the report's (block if any
    point fails the citation check)."""
    recs = periods.period_records(conn, period)
    sections = []
    for section in sections_for(profile, period.kind):
        part = {"number": section["number"], "title": section["title"],
                "blank": section.get("blank"), "groups": []}
        if section["source"] == "records":
            if section.get("by_month"):
                for heading, rows in by_month(recs):
                    part["groups"].append({"heading": heading, "points": ask_points(
                        llm, section, f"{heading} ({period.label})", rows, profile)})
            else:
                part["groups"].append({"heading": None, "points": ask_points(
                    llm, section, period.label, recs, profile)})
        sections.append(part)
    draft = {"kind": period.kind, "label": period.label, "start": period.start.isoformat(),
             "end": period.end.isoformat(), "days_used": len(recs), "sections": sections}
    issues = citations.check_report(draft, period, recs, profile)
    if not recs:
        issues.append({"text": f"no records in {period.label}: import or log days first",
                       "severity": citations.BLOCK})
    return draft, issues
