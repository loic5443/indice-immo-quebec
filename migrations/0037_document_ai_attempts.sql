CREATE TABLE document_ai_attempts (
 id INTEGER PRIMARY KEY,
 user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 profile TEXT NOT NULL,
 started_at INTEGER NOT NULL,
 status TEXT NOT NULL DEFAULT 'reserved',
 seconds REAL,
 consent_version TEXT NOT NULL
);
CREATE INDEX document_ai_attempts_day ON document_ai_attempts(started_at,user_id);
