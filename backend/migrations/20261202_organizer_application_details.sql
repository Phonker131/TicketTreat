-- No backfill: pre-existing applications stay on the original workflow.
ALTER TABLE demo_organizer_applications ADD COLUMN IF NOT EXISTS details_json TEXT;
ALTER TABLE demo_organizer_applications ADD COLUMN IF NOT EXISTS requested_fields_json TEXT;
ALTER TABLE demo_organizer_applications ADD COLUMN IF NOT EXISTS application_updated_at TIMESTAMPTZ;
