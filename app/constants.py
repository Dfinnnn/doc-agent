"""Names shared across layers, defined once here (Part 18). Values that come from a
profile (columns, modes, the logbook's Week 1) are read from the profile instead."""

# How the app writes a date in targets, tool arguments and messages
DATE_FORMAT = "%d/%m/%Y"

# A Sheet row's time fields, in column order
TIME_FIELDS = ("clock_in", "clock_out", "break_time")

# A Sheet row's text fields (one item per line in the cell)
SHEET_TEXT_FIELDS = ["tasks", "challenges", "learnings", "next_steps"]
