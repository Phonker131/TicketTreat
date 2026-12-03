-- New seller-initiated Stripe Accounts v2 provisioning intentions.
-- Apply after the finance foundation migration; never truncate in rollback.
CREATE TABLE IF NOT EXISTS tt_stripe_account_provisions (
  owner_account_id INTEGER PRIMARY KEY REFERENCES demo_web_accounts(id),
  country VARCHAR(2) NOT NULL CONSTRAINT ck_stripe_provision_country CHECK (country = 'CZ'),
  dashboard VARCHAR(20) NOT NULL CONSTRAINT ck_stripe_provision_dashboard
    CHECK (dashboard IN ('full', 'express')),
  entity_type VARCHAR(20) NOT NULL CONSTRAINT ck_stripe_provision_entity_type
    CHECK (entity_type IN ('individual', 'company')),
  contact_email VARCHAR(255) NOT NULL,
  display_name VARCHAR(255) NOT NULL,
  account_id VARCHAR(100) UNIQUE,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
