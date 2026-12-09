"""Upgrades the history database to the newest schema, one numbered migration at a time.

Each migration is a file in this folder named "<number>_<what>.sql" (001, 002...).
The database remembers how far it got in SQLite's own version number (user_version).
On start, every migration above that number runs, in order, each inside one
transaction together with the new version number: a migration that fails changes
nothing, and the next start tries it again. Before the first pending migration,
the database file is copied next to itself, because it holds the undo data.
"""

import re
import sqlite3
from datetime import datetime
from pathlib import Path

FOLDER = Path(__file__).parent


def load_migrations():
    """[(number, sql)] for every migration file, in order. The numbers must be 1, 2, 3..."""
    found = []
    for path in sorted(FOLDER.glob("*.sql")):
        match = re.fullmatch(r"(\d{3})_\w+\.sql", path.name)
        if not match:
            raise RuntimeError(f"Migration file name not understood: {path.name}")
        found.append((int(match.group(1)), path.read_text(encoding="utf-8")))
    numbers = [number for number, _ in found]
    if numbers != list(range(1, len(numbers) + 1)):
        raise RuntimeError(f"Migration numbers must be 1, 2, 3... without gaps: {numbers}")
    return found


def version(conn):
    return conn.execute("PRAGMA user_version").fetchone()[0]


def has_tables(conn):
    return conn.execute("SELECT COUNT(*) FROM sqlite_master WHERE type = 'table'").fetchone()[0] > 0


def backup(conn, path, current):
    """Copy the database next to itself, e.g. "agent.db" -> "agent before v1 2026-12-08 153000.db".
    Uses SQLite's own backup, so the copy is whole even with the file open. Returns the copy's path."""
    copy = path.with_name(f"{path.stem} before v{current + 1} {datetime.now():%Y-%m-%d %H%M%S}{path.suffix}")
    target = sqlite3.connect(copy)
    try:
        conn.backup(target)
    finally:
        target.close()
    return copy


def migrate(conn, path):
    """Run every pending migration. Returns the backup's path, or None if nothing ran
    (or the database was brand new, so there was nothing to keep)."""
    migrations = load_migrations()
    current = version(conn)
    newest = len(migrations)
    if current > newest:
        # a newer database opened by older code: its tables may not match what this code expects
        raise RuntimeError(f"The database is at version {current}, but this code only knows up to "
                           f"version {newest}. It was made by a newer version of the app; "
                           f"start that version instead.")
    pending = [(number, sql) for number, sql in migrations if number > current]
    if not pending:
        return None
    copy = backup(conn, Path(path), current) if has_tables(conn) else None
    for number, sql in pending:
        try:
            # executescript would commit by itself between statements; BEGIN ... COMMIT
            # makes the migration and its version number one step that fully happens or not
            conn.executescript(f"BEGIN;\n{sql}\nPRAGMA user_version = {number};\nCOMMIT;")
        except sqlite3.Error as error:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise RuntimeError(f"Database migration {number:03d} failed and was undone; "
                               f"the database is at version {version(conn)}: {error}") from error
    return copy
