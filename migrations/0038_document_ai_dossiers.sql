CREATE TABLE document_ai_dossiers (
 id INTEGER PRIMARY KEY,
 user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 profile TEXT NOT NULL,
 label TEXT NOT NULL,
 result_json TEXT NOT NULL,
 fingerprint TEXT NOT NULL,
 version INTEGER NOT NULL DEFAULT 1,
 created_at INTEGER NOT NULL,
 updated_at INTEGER NOT NULL,
 UNIQUE(user_id,fingerprint)
);
CREATE INDEX document_ai_dossier_owner ON document_ai_dossiers(user_id,updated_at);
