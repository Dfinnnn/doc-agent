-- The app's own record of each day (scope-v2 §3). One record per workspace and day;
-- every change is a new row in record_versions, and the record points at its current one.

CREATE TABLE records (
    id INTEGER PRIMARY KEY,
    workspace TEXT NOT NULL,
    day TEXT NOT NULL,                    -- ISO date, e.g. 2026-08-17
    current_version INTEGER REFERENCES record_versions(id),  -- NULL: no record right now (after an undo)
    created_at TEXT NOT NULL,
    UNIQUE (workspace, day)
);

CREATE TABLE record_versions (
    id INTEGER PRIMARY KEY,
    record_id INTEGER NOT NULL REFERENCES records(id),
    workspace TEXT NOT NULL,
    operation_id INTEGER REFERENCES operations(id),  -- the approved change that saved it
    previous_version INTEGER REFERENCES record_versions(id),  -- what the record pointed at before
    origin TEXT NOT NULL,                 -- log_update, refine, write_sheet_rows, import, undo
    mode TEXT NOT NULL,
    clock_in TEXT NOT NULL,
    clock_out TEXT NOT NULL,
    break_time TEXT NOT NULL,
    tasks TEXT NOT NULL,                  -- JSON [{"text", "project", "origin"}]
    challenges TEXT NOT NULL,             -- JSON [{"text", "origin"}], same for the next two
    learnings TEXT NOT NULL,
    next_steps TEXT NOT NULL,
    source_notes TEXT NOT NULL,           -- the user's words, exactly as written
    saved_at TEXT NOT NULL
);

CREATE INDEX record_versions_by_record ON record_versions(record_id);
CREATE INDEX record_versions_by_operation ON record_versions(operation_id);

-- History is append-only: a version is never changed or removed, only the record's pointer moves
CREATE TRIGGER record_versions_never_change BEFORE UPDATE ON record_versions
BEGIN SELECT RAISE(ABORT, 'record versions are never changed'); END;

CREATE TRIGGER record_versions_never_removed BEFORE DELETE ON record_versions
BEGIN SELECT RAISE(ABORT, 'record versions are never removed'); END;
