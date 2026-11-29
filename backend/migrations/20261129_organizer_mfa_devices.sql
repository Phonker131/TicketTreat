-- Add independent organizer TOTP keys without changing existing single-factor records.
-- A reviewed production-equivalent backup/restore rehearsal is required before applying.
CREATE TABLE IF NOT EXISTS demo_mfa_extra_devices (
    id SERIAL PRIMARY KEY,
    account_id INTEGER NOT NULL REFERENCES demo_web_accounts(id) ON DELETE CASCADE,
    label VARCHAR(48) NOT NULL,
    encrypted_secret BYTEA NOT NULL,
    created_at TIMESTAMPTZ NOT NULL,
    enabled_at TIMESTAMPTZ,
    last_counter INTEGER,
    enrollment_session_hash VARCHAR(64),
    enrollment_expires_at TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS ix_demo_mfa_extra_devices_account_id
    ON demo_mfa_extra_devices (account_id);
CREATE TABLE IF NOT EXISTS demo_mfa_device_audit (
    id SERIAL PRIMARY KEY,
    account_id INTEGER NOT NULL,
    device_id INTEGER,
    action VARCHAR(32) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_demo_mfa_device_audit_account_id
    ON demo_mfa_device_audit (account_id);
