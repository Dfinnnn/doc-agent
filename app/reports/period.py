"""A report's period (a week, a month, or Weeks a to b) and the records inside it.
Week dates are computed from Week 1 (profiles/logbook.json), never read from a header."""

import calendar
from dataclasses import dataclass
from datetime import date, timedelta

from app import config
from app.store import records

WEEK1_MONDAY = date.fromisoformat(config.LOGBOOK["week1_monday"])


@dataclass(frozen=True)
class Period:
    kind: str     # "weekly", "monthly" or "final"
    label: str    # e.g. "Week 3", "October 2026", "Weeks 1-16"
    start: date
    end: date     # inclusive

    def holds(self, day):
        return self.start <= day <= self.end


def _week_span(week):
    if week < 1:
        raise ValueError("weeks start at Week 1")
    monday = WEEK1_MONDAY + timedelta(weeks=week - 1)
    return monday, monday + timedelta(days=6)  # Monday to Sunday


def week(number):
    start, end = _week_span(number)
    return Period("weekly", f"Week {number}", start, end)


def month(year, number):
    if not 1 <= number <= 12:
        raise ValueError("month must be 1 to 12")
    last = calendar.monthrange(year, number)[1]
    return Period("monthly", f"{calendar.month_name[number]} {year}",
                  date(year, number, 1), date(year, number, last))


def weeks(first, last):
    if last < first:
        raise ValueError("the last week is before the first")
    return Period("final", f"Weeks {first}-{last}", _week_span(first)[0], _week_span(last)[1])


def period_records(conn, period, workspace=records.DEFAULT_WORKSPACE):
    """The current record of every day inside the period, oldest first. Nothing outside
    the period is returned, so nothing outside it can be sent to the model (rule R16)."""
    return records.between(conn, period.start.isoformat(), period.end.isoformat(), workspace)
