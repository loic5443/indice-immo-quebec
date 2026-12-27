-- Private 999 CAD/year pilot. No addresses or codes are pre-seeded.
CREATE TABLE professional_pilot_grants (
    email TEXT PRIMARY KEY COLLATE NOCASE,
    code_hash TEXT UNIQUE,
    granted_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    granted_at INTEGER NOT NULL,
    user_id INTEGER UNIQUE REFERENCES users(id) ON DELETE CASCADE,
    redeemed_at INTEGER
);
CREATE TABLE professional_pilot_prices (
    price_id TEXT PRIMARY KEY,
    mode TEXT NOT NULL CHECK(mode IN ('test','live')),
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at INTEGER NOT NULL
);
