-- One row per model call (Part 23). Small and safe: no prompt or reply text,
-- no key or provider address. The content lives in operations and events.

CREATE TABLE llm_calls (
    id INTEGER PRIMARY KEY,
    run_id INTEGER REFERENCES runs(id),   -- NULL for a check run outside a chat
    workspace TEXT NOT NULL,
    at TEXT NOT NULL,
    model TEXT NOT NULL,
    kind TEXT NOT NULL,                   -- tools or json
    step TEXT NOT NULL,                   -- which part of the app asked, fixed in code
    tokens_in INTEGER,                    -- NULL when the provider did not say
    tokens_out INTEGER,
    ms INTEGER NOT NULL,
    outcome TEXT NOT NULL,                -- ok or error
    error TEXT                            -- plain reason, short; never the raw provider text
);

CREATE INDEX llm_calls_by_run ON llm_calls(run_id);
