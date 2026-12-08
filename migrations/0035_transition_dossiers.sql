ALTER TABLE billing_accounts ADD COLUMN purchased_price_id TEXT NOT NULL DEFAULT '';
ALTER TABLE billing_accounts ADD COLUMN period_start INTEGER NOT NULL DEFAULT 0;
ALTER TABLE billing_accounts ADD COLUMN purchased_offer TEXT NOT NULL DEFAULT 'premium';
CREATE TABLE transition_dossiers (
 id INTEGER PRIMARY KEY,
 user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 label TEXT NOT NULL,
 inputs_json TEXT NOT NULL,
 baseline_minutes INTEGER,
 preparation_seconds INTEGER NOT NULL DEFAULT 0,
 version INTEGER NOT NULL DEFAULT 1,
 created_at INTEGER NOT NULL,
 updated_at INTEGER NOT NULL,
 deleted INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX transition_owner ON transition_dossiers(user_id,created_at);
