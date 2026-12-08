"""The University Logbook (.docx) adapter's front door: the names the rest of the app uses.

The work is done in the files of this folder: layout.py (template layout and week
maths), settings.py (chat-changeable settings and style), files.py (open, check,
save safely, back up), reader.py (read day rows), shape.py (week-table checks) and
writer.py (every change). This file only re-exports their public names; none of
them imports from here.

In a test, fake a function in its own file (e.g. files.save), not here: the names
below are copies, and the code inside this folder never looks them up here.
"""

from app.integrations.logbook_docx.files import (
    BACKUP_FOLDER, backup, check_writable, open_logbook, save, word_owner_files,
)
from app.integrations.logbook_docx.layout import (
    BULLET, DATE_FORMAT, DAY_HEADER, DAYS_PER_WEEK, FIRST_DAY_ROW, SUPERVISOR_LABEL, WEEK1_MONDAY,
    cell_text, find_week_tables, week_dates, week_header, week_of,
)
from app.integrations.logbook_docx.reader import read_logbook, week_count
from app.integrations.logbook_docx.settings import SETTINGS, get_setting, set_setting, signed_week
from app.integrations.logbook_docx.shape import order_problems
from app.integrations.logbook_docx.writer import (
    add_week_table, reformat_entries, restore_entry, write_entry,
)
