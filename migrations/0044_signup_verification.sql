CREATE TABLE signup_challenges (
    challenge_hash TEXT PRIMARY KEY,
    identity_hash TEXT NOT NULL,
    code_hash TEXT NOT NULL,
    expires_at INTEGER NOT NULL,
    attempts INTEGER NOT NULL DEFAULT 0 CHECK (attempts BETWEEN 0 AND 5)
);
CREATE INDEX signup_challenge_expiry ON signup_challenges(expires_at);
