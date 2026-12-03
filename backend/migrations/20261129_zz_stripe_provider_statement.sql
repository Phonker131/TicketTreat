-- Read-only provider evidence; does not initiate, approve or execute payments.
-- Keep separate from ticket-sale ledger and self-reported organizer expenses.
CREATE TABLE IF NOT EXISTS tt_stripe_balance_evidence (
  stripe_txn_id VARCHAR(120) PRIMARY KEY,
  owner_account_id INTEGER NOT NULL REFERENCES demo_web_accounts(id),
  connected_account VARCHAR(100) NOT NULL,
  category VARCHAR(60) NOT NULL,
  source_reference VARCHAR(120),
  amount_minor BIGINT NOT NULL,
  fee_minor BIGINT NOT NULL,
  net_minor BIGINT NOT NULL,
  currency VARCHAR(3) NOT NULL CONSTRAINT ck_stripe_balance_evidence_currency
    CHECK (currency IN ('CZK','EUR')),
  occurred_at TIMESTAMPTZ NOT NULL,
  recorded_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  CONSTRAINT ck_stripe_balance_evidence_net CHECK (net_minor = amount_minor - fee_minor)
);
CREATE INDEX IF NOT EXISTS ix_tt_stripe_balance_evidence_owner_month
  ON tt_stripe_balance_evidence(owner_account_id,currency,occurred_at);

CREATE TABLE IF NOT EXISTS tt_stripe_reconciliation_runs (
  id BIGSERIAL PRIMARY KEY,
  owner_account_id INTEGER NOT NULL REFERENCES demo_web_accounts(id),
  connected_account VARCHAR(100) NOT NULL,
  period VARCHAR(7) NOT NULL,
  currency VARCHAR(3) NOT NULL,
  provider_complete BOOLEAN NOT NULL,
  transaction_count INTEGER NOT NULL,
  provider_charge_minor BIGINT NOT NULL,
  provider_refund_minor BIGINT NOT NULL,
  provider_fee_minor BIGINT NOT NULL,
  provider_payout_outflow_minor BIGINT NOT NULL,
  provider_balance_net_minor BIGINT NOT NULL,
  payout_status_complete BOOLEAN NOT NULL,
  payout_stripe_paid_minor BIGINT NOT NULL,
  payout_in_flight_minor BIGINT NOT NULL,
  payout_failed_minor BIGINT NOT NULL,
  ledger_sales_minor BIGINT NOT NULL,
  ledger_refunds_minor BIGINT NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_tt_stripe_reconciliation_runs_recent
  ON tt_stripe_reconciliation_runs(owner_account_id,period,currency,created_at DESC);

-- Provider facts and past comparisons must not be rewritten or deleted.
CREATE TRIGGER tt_stripe_balance_evidence_immutable BEFORE UPDATE OR DELETE
  ON tt_stripe_balance_evidence FOR EACH ROW EXECUTE FUNCTION tt_finance_forbid_mutation();
CREATE TRIGGER tt_stripe_reconciliation_runs_immutable BEFORE UPDATE OR DELETE
  ON tt_stripe_reconciliation_runs FOR EACH ROW EXECUTE FUNCTION tt_finance_forbid_mutation();
