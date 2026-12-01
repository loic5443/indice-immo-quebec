CREATE TABLE business_requests (
 id INTEGER PRIMARY KEY,
 user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 kind TEXT NOT NULL CHECK(kind IN ('team','visibility')),
 company TEXT NOT NULL,
 sector TEXT NOT NULL,
 seats INTEGER NOT NULL CHECK(seats BETWEEN 1 AND 1000),
 need TEXT NOT NULL,
 status TEXT NOT NULL DEFAULT 'new' CHECK(status IN ('new','reviewing','quoted','closed','withdrawn')),
 quote_cents INTEGER,
 quote_period TEXT CHECK(quote_period IN ('once','month')),
 quote_details TEXT NOT NULL DEFAULT '',
 quote_valid_until TEXT,
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX business_requests_owner ON business_requests(user_id,created_at);
