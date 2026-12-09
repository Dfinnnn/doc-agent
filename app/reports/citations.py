"""The citation check for reports (plan-v2 §3a). Code, not the model:
- every point ends with the dates it comes from, e.g. "(02/10, 05/10)";
- every cited date is inside the report's period and has a record;
- every name and number in the point appears in those records.
A point that fails is a block issue. A point that cites a record holding an approved
suggestion in the section's fields is marked "from an approved suggestion"."""

import re
from datetime import date, datetime

from app.validation.checks import added_facts

# The same issue shape as app.tools.common.issue (this layer sits below the tools)
BLOCK, WARN = "block", "warn"
SUGGESTION_MARK = "from an approved suggestion"

# A citation at the end of a point: "(02/10)" or "(02/10, 05/10)", maybe followed by "."
CITATION = re.compile(r"\(\s*([^()]*?)\s*\)\s*\.?\s*$")
DATE_LIKE = re.compile(r"^\d{1,2}/\d{1,2}$")


def _issue(text, severity):
    return {"text": text, "severity": severity}


def split_citation(text):
    """(body, [cited tokens]) or (text, None) if the point ends with no citation."""
    match = CITATION.search(text)
    if not match:
        return text, None
    tokens = [t.strip() for t in match.group(1).split(",")]
    if not tokens or not all(DATE_LIKE.match(t) for t in tokens):
        return text, None
    return text[:match.start()].rstrip(), tokens


def resolve(token, period, date_format):
    """The date a "dd/mm" token means inside the period's years, preferring one inside
    the period. Returns (date or None, inside the period?)."""
    try:
        parsed = datetime.strptime(f"{token}/2000", f"{date_format}/%Y")  # 2000: 29/02 ok
    except ValueError:
        return None, False
    found = None
    for year in range(period.start.year, period.end.year + 1):
        try:
            day = date(year, parsed.month, parsed.day)
        except ValueError:
            continue
        if period.holds(day):
            return day, True
        found = found or day
    return found, False


def record_text(record, fields=None):
    """All the words of a record a point may use, lowercased: its text, projects and Mode."""
    parts = [record.get("mode", "")]
    for name in fields or ("tasks", "challenges", "learnings", "next_steps"):
        for item in record.get(name, []):
            parts += [item.get("text", ""), item.get("project", "")]
    return "\n".join(parts).lower()


def check_point(text, section, period, by_day, profile):
    """Check one point. Returns (issues, suggested)."""
    body, tokens = split_citation(text)
    if tokens is None:
        return [_issue(f"no citation: end the point with its dates, e.g. "
                       f"{profile['citation']['example']}", BLOCK)], False
    issues, cited = [], []
    for token in tokens:
        day, inside = resolve(token, period, profile["citation"]["date_format"])
        if day is None:
            issues.append(_issue(f"cited date {token} is not a date", BLOCK))
        elif not inside:
            issues.append(_issue(f"cited date {token} is outside {period.label}", BLOCK))
        elif day.isoformat() not in by_day:
            issues.append(_issue(f"cited date {token} has no record", BLOCK))
        else:
            cited.append(by_day[day.isoformat()])
    if cited and not issues:
        added = added_facts(body, "\n".join(record_text(r) for r in cited))
        if added:
            issues.append(_issue(f"not in the cited records: {', '.join(added)}", BLOCK))
    if len(body.split()) > profile["max_words_per_point"]:
        issues.append(_issue(f"longer than {profile['max_words_per_point']} words", WARN))
    suggested = any(item.get("origin") == "suggested"
                    for r in cited for name in section["fields"] for item in r.get(name, []))
    return issues, suggested


def check_report(draft, period, period_records, profile):
    """Check every point of a report draft in place (each point gets "issues" and
    "suggested"). Returns the report's own issues: one block issue if any point fails."""
    by_day = {r["day"]: r for r in period_records}
    sections = {s["number"]: s for s in profile["sections"]}
    failing, issues = 0, []
    for part in draft["sections"]:
        section = sections[part["number"]]
        points = [p for group in part.get("groups", []) for p in group["points"]]
        for point in points:
            point["issues"], point["suggested"] = check_point(point["text"], section, period,
                                                              by_day, profile)
            failing += any(i["severity"] == BLOCK for i in point["issues"])
        if len(points) > profile["max_points_per_section"]:
            issues.append(_issue(f"section {part['number']} has {len(points)} points; the "
                                 f"profile allows {profile['max_points_per_section']}", WARN))
    if failing:
        issues.insert(0, {**_issue(f"{failing} point(s) fail the citation check: leave them "
                                   "out or redraft before saving", BLOCK), "points": True})
    return issues
