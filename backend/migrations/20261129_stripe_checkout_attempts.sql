-- Additive only. Apply on a staging clone before enabling Stripe. No charges are
-- created by migration. Payment attempts and webhook receipts are auditable.
CREATE TABLE IF NOT EXISTS tt_stripe_checkout_attempts (
  attempt_id VARCHAR(32) PRIMARY KEY,
  event_id INTEGER NOT NULL REFERENCES events(id),
  guest_id INTEGER NOT NULL REFERENCES demo_guests(id),
  owner_account_id INTEGER NOT NULL REFERENCES demo_web_accounts(id),
  connected_account VARCHAR(100) NOT NULL,
  amount_minor BIGINT NOT NULL CHECK (amount_minor >= 50),
  currency VARCHAR(3) NOT NULL CONSTRAINT ck_stripe_attempt_currency CHECK (currency IN ('CZK','EUR')),
  status VARCHAR(20) NOT NULL DEFAULT 'creating' CONSTRAINT ck_stripe_attempt_status
    CHECK (status IN ('creating','open','paid','refunded','expired','failed','needs_review')),
  session_id VARCHAR(200) UNIQUE,
  payment_intent_id VARCHAR(200) UNIQUE,
  checkout_url TEXT,
  source VARCHAR(40) NOT NULL DEFAULT 'direct',
  language VARCHAR(2) NOT NULL DEFAULT 'en',
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  expires_at TIMESTAMPTZ NOT NULL,
  paid_at TIMESTAMPTZ,
  review_reason VARCHAR(60),
  CONSTRAINT ck_stripe_attempt_expiry CHECK (expires_at > created_at)
);
CREATE INDEX IF NOT EXISTS ix_tt_stripe_attempts_event_hold
  ON tt_stripe_checkout_attempts(event_id,status,expires_at);
CREATE INDEX IF NOT EXISTS ix_tt_stripe_attempts_guest
  ON tt_stripe_checkout_attempts(guest_id,event_id,created_at DESC);
CREATE TABLE IF NOT EXISTS tt_stripe_webhook_receipts (
  stripe_event_id VARCHAR(200) PRIMARY KEY,
  attempt_id VARCHAR(32) NOT NULL REFERENCES tt_stripe_checkout_attempts(attempt_id),
  event_type VARCHAR(90) NOT NULL,
  processed_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
-- Tie each issued QR to exactly the paid attempt responsible for it. A late
-- refund of an older order must never revoke a newer legitimate purchase.
ALTER TABLE demo_tickets ADD COLUMN IF NOT EXISTS stripe_attempt_id VARCHAR(32)
  REFERENCES tt_stripe_checkout_attempts(attempt_id);
CREATE UNIQUE INDEX IF NOT EXISTS uq_demo_ticket_stripe_attempt_id
  ON demo_tickets(stripe_attempt_id);
