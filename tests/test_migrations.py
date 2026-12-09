"""The history database upgrades itself on start (rule R12): numbered migrations,
each one all-or-nothing, with a copy of the database made before the first one.
Every test uses its own database file in pytest's temporary folder."""

import sqlite3

import pytest

from app.store import migrations
from app.store.db import WRITTEN, Store

# Exactly what db.py made before migrations existed (its SCHEMA, Part 21 / 808d5cd)
TODAY_SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY,
    started_at TEXT, message TEXT, provider TEXT, model TEXT
);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY,
    run_id INTEGER REFERENCES runs(id),
    at TEXT, kind TEXT, data TEXT
);
CREATE TABLE IF NOT EXISTS operations (
    id INTEGER PRIMARY KEY,
    run_id INTEGER REFERENCES runs(id),
    kind TEXT, target TEXT,
    proposal TEXT, issues TEXT,
    before TEXT, after TEXT,
    status TEXT, error TEXT,
    created_at TEXT, updated_at TEXT
);
"""
LATEST = len(migrations.load_migrations())


@pytest.fixture
def todays_database(tmp_path):
    """A database made the way db.py made it until now: user_version 0, tables
    present, one run with one written change (its undo data)."""
    path = tmp_path / "agent.db"
    conn = sqlite3.connect(path)
    conn.executescript(TODAY_SCHEMA)
    conn.execute("INSERT INTO runs (started_at, message) VALUES ('2026-12-01T09:00:00', 'log it')")
    conn.execute("INSERT INTO operations (run_id, kind, target, before, after, status) "
                 "VALUES (1, 'sheet_row', '01/12/2026', '{\"tasks\": \"\"}', '{\"tasks\": \"x\"}', ?)",
                 (WRITTEN,))
    conn.commit()
    conn.close()
    return path


def read(path, sql):
    conn = sqlite3.connect(path)
    try:
        return conn.execute(sql).fetchall()
    finally:
        conn.close()


def names(path, kind):
    return {row[0] for row in read(path, f"SELECT name FROM sqlite_master WHERE type = '{kind}'")}


def copies(folder):
    return sorted(p.name for p in folder.iterdir() if " before v" in p.name)


def test_a_new_database_gets_every_migration_and_no_copy(tmp_path):
    store = Store(tmp_path / "agent.db")
    assert read(tmp_path / "agent.db", "PRAGMA user_version") == [(LATEST,)]
    assert {"runs", "events", "operations"} <= names(tmp_path / "agent.db", "table")
    assert store.backup is None and copies(tmp_path) == []  # nothing to keep yet


def test_todays_database_upgrades_and_keeps_its_data(todays_database):
    store = Store(todays_database)
    assert read(todays_database, "PRAGMA user_version") == [(LATEST,)]
    assert store.operation(1)["after"] == {"tasks": "x"}  # the undo data is still there
    assert {"events_by_run", "operations_by_run_status", "operations_by_status_kind"} <= names(
        todays_database, "index")


def test_migration_001_makes_the_same_tables_as_todays_code(tmp_path, todays_database, monkeypatch):
    real = migrations.load_migrations
    monkeypatch.setattr(migrations, "load_migrations", lambda: real()[:1])  # 001 only
    Store(tmp_path / "new.db")
    table_sql = "SELECT name, sql FROM sqlite_master WHERE type = 'table' ORDER BY name"
    assert read(tmp_path / "new.db", table_sql) == read(todays_database, table_sql)


def test_a_copy_is_made_before_the_upgrade(todays_database):
    store = Store(todays_database)
    assert copies(todays_database.parent) == [store.backup.name]
    assert store.backup.name.startswith("agent before v1 ")
    assert read(store.backup, "PRAGMA user_version") == [(0,)]  # the database as it was
    assert read(store.backup, "SELECT target FROM operations") == [("01/12/2026",)]


def test_a_second_start_runs_nothing_and_makes_no_copy(todays_database):
    Store(todays_database)
    first = copies(todays_database.parent)
    assert Store(todays_database).backup is None
    assert copies(todays_database.parent) == first


def test_a_migration_that_fails_halfway_changes_nothing(todays_database, monkeypatch):
    broken = (LATEST + 1, "CREATE TABLE half_done (x);\nINSERT INTO no_such_table VALUES (1);")
    real = migrations.load_migrations
    monkeypatch.setattr(migrations, "load_migrations", lambda: real() + [broken])
    with pytest.raises(RuntimeError, match=f"migration {LATEST + 1:03d} failed and was undone"):
        Store(todays_database)
    assert read(todays_database, "PRAGMA user_version") == [(LATEST,)]  # the good ones stay
    assert "half_done" not in names(todays_database, "table")  # the half-made table is gone
    assert read(todays_database, "SELECT target FROM operations") == [("01/12/2026",)]


def test_no_upgrade_without_its_copy(todays_database, monkeypatch):
    def fails(conn, path, current):
        raise OSError("disk full")
    monkeypatch.setattr(migrations, "backup", fails)
    with pytest.raises(OSError, match="disk full"):
        Store(todays_database)
    assert read(todays_database, "PRAGMA user_version") == [(0,)]
    assert names(todays_database, "index") == set()


def test_a_newer_database_is_refused_by_older_code(tmp_path):
    path = tmp_path / "agent.db"
    Store(path).conn.close()
    conn = sqlite3.connect(path)
    conn.execute(f"PRAGMA user_version = {LATEST + 1}")
    conn.commit()
    conn.close()
    with pytest.raises(RuntimeError, match=f"version {LATEST + 1}, but this code only knows up to version {LATEST}"):
        Store(path)
    assert read(path, "PRAGMA user_version") == [(LATEST + 1,)]  # left as it was
    assert copies(tmp_path) == []


def test_migration_files_are_numbered_without_gaps():
    assert [number for number, _ in migrations.load_migrations()] == list(range(1, LATEST + 1))
