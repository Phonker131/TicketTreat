-- Explicit public organizer website, independent of the venue website.
ALTER TABLE demo_event_details ADD COLUMN IF NOT EXISTS organizer_url VARCHAR(2048);
