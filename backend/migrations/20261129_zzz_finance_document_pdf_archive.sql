-- Private immutable evidence PDF snapshots. Neither these documents nor their
-- underlying payment confirmations are automatically VAT invoices.
-- Keep backed-up copies for the retention period approved by Czech counsel.
CREATE TABLE IF NOT EXISTS tt_finance_document_payloads (
  document_id BIGINT PRIMARY KEY REFERENCES tt_finance_documents(id),
  owner_account_id INTEGER NOT NULL REFERENCES demo_web_accounts(id),
  source_key VARCHAR(200) NOT NULL,
  snapshot_json TEXT NOT NULL,
  pdf_bytes BYTEA NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  CONSTRAINT uq_finance_document_source UNIQUE(owner_account_id, source_key),
  CONSTRAINT ck_finance_pdf_not_empty CHECK (length(pdf_bytes) > 0)
);
CREATE INDEX IF NOT EXISTS ix_tt_finance_document_payloads_owner
  ON tt_finance_document_payloads(owner_account_id);
CREATE TRIGGER tt_finance_document_payloads_immutable
  BEFORE UPDATE OR DELETE ON tt_finance_document_payloads
  FOR EACH ROW EXECUTE FUNCTION tt_finance_forbid_mutation();
