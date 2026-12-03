-- Additive, no historical decisions are rewritten.
ALTER TABLE demo_organizer_applications ADD COLUMN IF NOT EXISTS decision_json TEXT;
ALTER TABLE demo_organizer_applications ADD COLUMN IF NOT EXISTS pending_review_json TEXT;
CREATE TABLE IF NOT EXISTS demo_organizer_application_reviews (
 id SERIAL PRIMARY KEY,
 account_id INTEGER NOT NULL REFERENCES demo_organizer_applications(account_id) ON DELETE CASCADE,
 reviewer_id INTEGER NOT NULL,
 outcome VARCHAR(24) NOT NULL CHECK(outcome IN ('awaiting_second','approved','rejected')),
 decision_json TEXT NOT NULL,
 created_at TIMESTAMPTZ NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_demo_organizer_application_reviews_account_id ON demo_organizer_application_reviews(account_id);
