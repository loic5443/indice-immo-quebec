ALTER TABLE document_ai_attempts ADD COLUMN input_tokens INTEGER;
ALTER TABLE document_ai_attempts ADD COLUMN output_tokens INTEGER;
ALTER TABLE document_ai_attempts ADD COLUMN paid INTEGER;
CREATE INDEX ai_usage_by_account ON document_ai_attempts(user_id,started_at);
