PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS registry_meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

INSERT OR IGNORE INTO registry_meta (key, value) VALUES ('schema_version', '1');

CREATE TABLE IF NOT EXISTS id_reservations (
    application_id TEXT PRIMARY KEY,
    reserved_at TEXT NOT NULL,
    reserved_by TEXT NOT NULL,
    consumed_at TEXT
);

CREATE TABLE IF NOT EXISTS applications (
    application_id TEXT PRIMARY KEY,
    source_path TEXT NOT NULL UNIQUE,
    profile_version_id TEXT,
    employer TEXT NOT NULL,
    role TEXT NOT NULL,
    external_reference TEXT,
    location TEXT,
    source_url TEXT,
    current_status TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    submitted_at TEXT,
    outcome TEXT,
    notes TEXT,
    source_hash TEXT NOT NULL,
    last_synced_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS application_queue (
    queue_id INTEGER PRIMARY KEY AUTOINCREMENT,
    original_url TEXT NOT NULL,
    canonical_url TEXT NOT NULL,
    status TEXT NOT NULL CHECK (
        status IN ('queued', 'active', 'completed', 'blocked', 'cancelled')
    ),
    application_id TEXT UNIQUE,
    enqueued_at TEXT NOT NULL,
    enqueued_by TEXT NOT NULL,
    claimed_at TEXT,
    completed_at TEXT,
    updated_at TEXT NOT NULL,
    attempts INTEGER NOT NULL DEFAULT 0,
    last_error TEXT,
    FOREIGN KEY (application_id) REFERENCES id_reservations(application_id)
);

CREATE INDEX IF NOT EXISTS idx_application_queue_fifo
    ON application_queue (status, queue_id);

CREATE UNIQUE INDEX IF NOT EXISTS idx_application_queue_one_active
    ON application_queue (status) WHERE status = 'active';

CREATE INDEX IF NOT EXISTS idx_applications_status
    ON applications (current_status, updated_at);

CREATE INDEX IF NOT EXISTS idx_applications_employer
    ON applications (employer, role);

CREATE TABLE IF NOT EXISTS application_events (
    event_id INTEGER PRIMARY KEY AUTOINCREMENT,
    application_id TEXT NOT NULL,
    event_type TEXT NOT NULL,
    previous_status TEXT,
    new_status TEXT,
    occurred_at TEXT NOT NULL,
    actor TEXT NOT NULL,
    note TEXT,
    payload_json TEXT,
    FOREIGN KEY (application_id) REFERENCES applications(application_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_application_events_timeline
    ON application_events (application_id, occurred_at, event_id);

CREATE TABLE IF NOT EXISTS follow_ups (
    follow_up_id INTEGER PRIMARY KEY AUTOINCREMENT,
    application_id TEXT NOT NULL,
    due_at TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('pending', 'completed', 'cancelled')),
    created_at TEXT NOT NULL,
    completed_at TEXT,
    note TEXT,
    FOREIGN KEY (application_id) REFERENCES applications(application_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_follow_ups_due
    ON follow_ups (status, due_at);

CREATE TABLE IF NOT EXISTS artifacts (
    application_id TEXT NOT NULL,
    artifact_key TEXT NOT NULL,
    relative_path TEXT NOT NULL,
    resolved_path TEXT NOT NULL,
    format TEXT,
    exists_on_disk INTEGER NOT NULL,
    source_hash TEXT,
    last_seen_at TEXT NOT NULL,
    PRIMARY KEY (application_id, artifact_key),
    FOREIGN KEY (application_id) REFERENCES applications(application_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS document_versions (
    application_id TEXT NOT NULL,
    document_type TEXT NOT NULL,
    source_path TEXT NOT NULL,
    document_version_id TEXT,
    document_status TEXT,
    source_hash TEXT NOT NULL,
    last_synced_at TEXT NOT NULL,
    PRIMARY KEY (application_id, document_type, source_path),
    FOREIGN KEY (application_id) REFERENCES applications(application_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS review_summaries (
    application_id TEXT NOT NULL,
    review_type TEXT NOT NULL,
    iteration INTEGER,
    status TEXT NOT NULL,
    recommendation TEXT,
    mandatory_requirement_coverage INTEGER,
    preferred_requirement_coverage INTEGER,
    evidence_strength INTEGER,
    ats_keyword_alignment INTEGER,
    recruiter_clarity INTEGER,
    motivation_quality INTEGER,
    source_path TEXT NOT NULL,
    source_hash TEXT NOT NULL,
    last_synced_at TEXT NOT NULL,
    PRIMARY KEY (application_id, review_type),
    FOREIGN KEY (application_id) REFERENCES applications(application_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS sync_state (
    source_path TEXT PRIMARY KEY,
    source_hash TEXT NOT NULL,
    last_synced_at TEXT NOT NULL
);

UPDATE registry_meta SET value = '2' WHERE key = 'schema_version';

PRAGMA user_version = 2;
