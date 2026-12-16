CREATE TABLE ai_capacity_alerts (
 day_utc INTEGER PRIMARY KEY, tries INTEGER NOT NULL DEFAULT 0,
 retry_after INTEGER NOT NULL DEFAULT 0, sent_at INTEGER
);
