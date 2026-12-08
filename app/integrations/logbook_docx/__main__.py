"""Read-only terminal view of the logbook's weeks and entries: python -m app.integrations.logbook_docx

There is no write command here on purpose: every write goes through the app,
with a preview, your approval, the history and undo.
"""

import sys

from app.integrations.logbook_docx.files import open_logbook
from app.integrations.logbook_docx.layout import find_week_tables, week_dates
from app.integrations.logbook_docx.reader import read_logbook

if len(sys.argv) > 1:
    sys.exit("Usage: python -m app.integrations.logbook_docx   (no arguments; it only reads)\n"
             "Writing is done in the app, with a preview and your approval.")

doc = open_logbook()
for week, table in enumerate(find_week_tables(doc), start=1):
    days = week_dates(week)
    print(f"Week {week}: computed {days[0]:%d/%m} - {days[-1]:%d/%m}"
          f"   header says: {table.cell(0, 0).text.strip()!r}")

records = read_logbook(doc)
filled = [r for r in records if r["activities"]]
print(f"\n{len(records)} day rows, {len(filled)} with activities")
for r in filled:
    print(f"  {r['date']:%d/%m/%Y}  {r['activities'][:60]!r}")
