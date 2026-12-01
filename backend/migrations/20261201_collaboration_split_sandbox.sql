-- TEST-ONLY split negotiation. Neither charges nor transfers are enabled.
-- Apply only after 20261201_event_collaborations.sql.
CREATE TABLE IF NOT EXISTS tt_event_split_versions (
    id SERIAL PRIMARY KEY,
    event_id INTEGER NOT NULL REFERENCES events(id) ON DELETE CASCADE,
    version INTEGER NOT NULL,
    membership_fingerprint VARCHAR(64) NOT NULL,
    status VARCHAR(16) NOT NULL CHECK (status IN ('pending', 'approved', 'rejected')),
    proposed_by_account_id INTEGER NOT NULL,
    proposed_at TIMESTAMPTZ NOT NULL,
    approved_at TIMESTAMPTZ,
    CONSTRAINT uq_tt_event_split_event_version UNIQUE (event_id, version)
);
CREATE INDEX IF NOT EXISTS ix_tt_event_split_versions_event_id ON tt_event_split_versions(event_id);

CREATE TABLE IF NOT EXISTS tt_event_split_shares (
    split_version_id INTEGER NOT NULL REFERENCES tt_event_split_versions(id) ON DELETE CASCADE,
    organization_account_id INTEGER NOT NULL,
    basis_points INTEGER NOT NULL CHECK (basis_points > 0 AND basis_points <= 10000),
    PRIMARY KEY (split_version_id, organization_account_id)
);

CREATE TABLE IF NOT EXISTS tt_event_split_approvals (
    split_version_id INTEGER NOT NULL REFERENCES tt_event_split_versions(id) ON DELETE CASCADE,
    organization_account_id INTEGER NOT NULL,
    approved_at TIMESTAMPTZ NOT NULL,
    PRIMARY KEY (split_version_id, organization_account_id)
);

CREATE TABLE IF NOT EXISTS tt_event_split_audit (
    id SERIAL PRIMARY KEY,
    event_id INTEGER NOT NULL,
    split_version_id INTEGER NOT NULL,
    actor_account_id INTEGER NOT NULL,
    action VARCHAR(24) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_tt_event_split_audit_event_id ON tt_event_split_audit(event_id);
