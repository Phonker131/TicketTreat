-- Additive, no activation or bank data stored. Existing reviews must be repeated.
ALTER TABLE tt_organizer_finance_profiles ADD COLUMN IF NOT EXISTS verified_payout_sha256 VARCHAR(64);
CREATE TABLE IF NOT EXISTS tt_stripe_seller_security_events (
  stripe_event_id VARCHAR(200) PRIMARY KEY,
  owner_account_id INTEGER NOT NULL REFERENCES demo_web_accounts(id),
  event_type VARCHAR(90) NOT NULL,
  processed_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
