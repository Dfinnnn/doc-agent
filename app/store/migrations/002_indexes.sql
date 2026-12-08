-- Indexes for the queries the store runs: a run's events, a run's changes by status,
-- and the changes waiting or written across runs.
CREATE INDEX IF NOT EXISTS events_by_run ON events (run_id);
CREATE INDEX IF NOT EXISTS operations_by_run_status ON operations (run_id, status);
CREATE INDEX IF NOT EXISTS operations_by_status_kind ON operations (status, kind);
