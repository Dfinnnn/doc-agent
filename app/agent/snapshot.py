"""Reads each document at most once for one preview, so showing 60 changes does not
open the logbook or a Sheet month 60 times."""

from app.integrations import logbook_docx, sheets


class Snapshot:
    """The documents as they are now, each read at most once: one Sheet month tab or
    the logbook is read the first time a preview needs it, then reused for every
    change in that preview. A read that fails is kept too, so it is not tried again
    for every change. Make a new Snapshot for each preview; writes and undo never
    use one, because they must see what is in the document at that moment."""

    def __init__(self):
        self.reads = {}  # ("sheet", year, month) or ("logbook",) -> records, or the error

    def _read(self, key, read):
        if key not in self.reads:
            try:
                self.reads[key] = read()
            except Exception as error:  # kept and raised again below, never hidden
                self.reads[key] = error
        found = self.reads[key]
        if isinstance(found, Exception):
            raise found
        return found

    def sheet_month(self, year, month):
        return self._read(("sheet", year, month), lambda: sheets.read_month(year, month))

    def logbook(self):
        return self._read(("logbook",), logbook_docx.read_logbook)
