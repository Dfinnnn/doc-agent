"""Where the read tools get their days: the app's records first (A10), so search and
summary no longer re-read every month tab. Only if the period has no records at all do
they read the work log's tabs, and the reply says which source was used; the two are
never mixed."""

from app.integrations import sheets
from app.store import records
from app.tools.common import months_between
from app.tools.proposals import CONTEXT

RECORDS_SOURCE = "the app's records"
TABS_SOURCE = "the work log's month tabs (the app has no records for this period)"


def days_between(start, end, skip_unreadable=True):
    """(days, source): the days from start to end (dates, both included) in work-log row
    shape, oldest first. skip_unreadable: leave out a month tab that cannot be read
    (else the error is raised). Only used when there are no records."""
    store = CONTEXT["store"]
    if store is not None:
        found = records.between(store.conn, start.isoformat(), end.isoformat())
        if found:
            return [records.as_row(r) for r in found], RECORDS_SOURCE
    days = []
    for year, month in months_between(start, end):
        try:
            rows = sheets.read_month(year, month)
        except Exception:
            if not skip_unreadable:
                raise
            continue
        days += [r for r in rows if start <= r["date"] <= end]
    return days, TABS_SOURCE
