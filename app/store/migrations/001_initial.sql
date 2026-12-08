-- The tables as they were before migrations existed (exactly the old db.py SCHEMA),
-- so a database already in use upgrades without errors.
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
