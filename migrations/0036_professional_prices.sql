CREATE TABLE professional_prices (
 price_id TEXT PRIMARY KEY,
 mode TEXT NOT NULL CHECK(mode IN ('test','live')),
 created_at INTEGER NOT NULL
);
