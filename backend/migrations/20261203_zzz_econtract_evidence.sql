-- No approval, publication, or acceptance is seeded. Restricted operator only.
CREATE TABLE IF NOT EXISTS tt_contract_signing_approvals (
 id SERIAL PRIMARY KEY, owner_account_id INTEGER NOT NULL REFERENCES demo_web_accounts(id),
 signer_account_id INTEGER NOT NULL REFERENCES demo_web_accounts(id),
 version VARCHAR(40) NOT NULL, cs_sha256 VARCHAR(64) NOT NULL, en_sha256 VARCHAR(64) NOT NULL,
 identity_json TEXT NOT NULL, reviewer_account_id INTEGER NOT NULL REFERENCES demo_web_accounts(id),
 reviewed_at TIMESTAMPTZ NOT NULL, revoked_at TIMESTAMPTZ,
 CONSTRAINT uq_contract_signing_approval UNIQUE(owner_account_id,version),
 CHECK(owner_account_id=signer_account_id AND reviewer_account_id<>signer_account_id),
 CHECK(cs_sha256 ~ '^[0-9a-f]{64}$' AND en_sha256 ~ '^[0-9a-f]{64}$')
);
CREATE TABLE IF NOT EXISTS tt_contract_evidence (
 id SERIAL PRIMARY KEY, acceptance_id BIGINT NOT NULL UNIQUE REFERENCES tt_organizer_contract_acceptances(id),
 owner_account_id INTEGER NOT NULL REFERENCES demo_web_accounts(id),
 approval_id INTEGER NOT NULL REFERENCES tt_contract_signing_approvals(id),
 version VARCHAR(40) NOT NULL, evidence_json TEXT NOT NULL, evidence_sha256 VARCHAR(64) NOT NULL,
 pdf_bytes BYTEA NOT NULL, pdf_sha256 VARCHAR(64) NOT NULL,
 seal_key_id VARCHAR(40) NOT NULL, seal_hmac VARCHAR(64) NOT NULL,
 CONSTRAINT uq_contract_evidence_owner_version UNIQUE(owner_account_id,version),
 CHECK(evidence_sha256 ~ '^[0-9a-f]{64}$' AND pdf_sha256 ~ '^[0-9a-f]{64}
 CHECK(octet_length(pdf_bytes) BETWEEN 1 AND 2000000)
);
CREATE OR REPLACE FUNCTION tt_protect_contract_evidence() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN RAISE EXCEPTION 'contract_evidence_immutable'; END; $$;
CREATE TRIGGER tt_contract_evidence_immutable BEFORE UPDATE OR DELETE ON tt_contract_evidence
 FOR EACH ROW EXECUTE FUNCTION tt_protect_contract_evidence();
CREATE OR REPLACE FUNCTION tt_protect_contract_approval() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF TG_OP='UPDATE' AND OLD.revoked_at IS NULL AND NEW.revoked_at IS NOT NULL
 AND (to_jsonb(OLD)-'revoked_at')=(to_jsonb(NEW)-'revoked_at') THEN RETURN NEW; END IF;
 RAISE EXCEPTION 'contract_approval_immutable';
END; $$;
CREATE TRIGGER tt_contract_approval_immutable BEFORE UPDATE OR DELETE ON tt_contract_signing_approvals
 FOR EACH ROW EXECUTE FUNCTION tt_protect_contract_approval();
 AND seal_hmac ~ '^[0-9a-f]{64}
 CHECK(octet_length(pdf_bytes) BETWEEN 1 AND 2000000)
);
CREATE OR REPLACE FUNCTION tt_protect_contract_evidence() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN RAISE EXCEPTION 'contract_evidence_immutable'; END; $$;
CREATE TRIGGER tt_contract_evidence_immutable BEFORE UPDATE OR DELETE ON tt_contract_evidence
 FOR EACH ROW EXECUTE FUNCTION tt_protect_contract_evidence();
CREATE OR REPLACE FUNCTION tt_protect_contract_approval() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF TG_OP='UPDATE' AND OLD.revoked_at IS NULL AND NEW.revoked_at IS NOT NULL
 AND (to_jsonb(OLD)-'revoked_at')=(to_jsonb(NEW)-'revoked_at') THEN RETURN NEW; END IF;
 RAISE EXCEPTION 'contract_approval_immutable';
END; $$;
CREATE TRIGGER tt_contract_approval_immutable BEFORE UPDATE OR DELETE ON tt_contract_signing_approvals
 FOR EACH ROW EXECUTE FUNCTION tt_protect_contract_approval();
),
 CHECK(octet_length(pdf_bytes) BETWEEN 1 AND 2000000)
);
CREATE OR REPLACE FUNCTION tt_protect_contract_evidence() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN RAISE EXCEPTION 'contract_evidence_immutable'; END; $$;
CREATE TRIGGER tt_contract_evidence_immutable BEFORE UPDATE OR DELETE ON tt_contract_evidence
 FOR EACH ROW EXECUTE FUNCTION tt_protect_contract_evidence();
CREATE OR REPLACE FUNCTION tt_protect_contract_approval() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF TG_OP='UPDATE' AND OLD.revoked_at IS NULL AND NEW.revoked_at IS NOT NULL
 AND (to_jsonb(OLD)-'revoked_at')=(to_jsonb(NEW)-'revoked_at') THEN RETURN NEW; END IF;
 RAISE EXCEPTION 'contract_approval_immutable';
END; $$;
CREATE TRIGGER tt_contract_approval_immutable BEFORE UPDATE OR DELETE ON tt_contract_signing_approvals
 FOR EACH ROW EXECUTE FUNCTION tt_protect_contract_approval();
