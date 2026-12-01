-- Independent organizer collaboration is event-scoped and opt-in. The event
-- ownership table remains unchanged; no financial or guest-list grants.
CREATE TABLE IF NOT EXISTS tt_event_collaborations (
  event_id INTEGER NOT NULL REFERENCES events(id) ON DELETE CASCADE,
  organization_account_id INTEGER NOT NULL REFERENCES demo_web_accounts(id) ON DELETE CASCADE,
  invited_by_account_id INTEGER NOT NULL,
  status VARCHAR(16) NOT NULL DEFAULT 'invited',
  invited_at TIMESTAMPTZ NOT NULL,
  accepted_at TIMESTAMPTZ,
  ended_at TIMESTAMPTZ,
  PRIMARY KEY (event_id, organization_account_id),
  CONSTRAINT ck_tt_event_collaboration_status CHECK (status IN ('invited', 'active', 'declined', 'revoked'))
);
CREATE INDEX IF NOT EXISTS ix_tt_event_collaborations_org_status
  ON tt_event_collaborations(organization_account_id, status);
CREATE INDEX IF NOT EXISTS ix_tt_event_collaborations_event_status
  ON tt_event_collaborations(event_id, status);

CREATE TABLE IF NOT EXISTS tt_event_collaboration_audit (
  id SERIAL PRIMARY KEY,
  event_id INTEGER NOT NULL,
  organization_account_id INTEGER NOT NULL,
  actor_account_id INTEGER NOT NULL,
  action VARCHAR(16) NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  CONSTRAINT ck_tt_event_collaboration_audit_action CHECK (action IN ('invite', 'accept', 'decline', 'revoke', 'leave'))
);
CREATE INDEX IF NOT EXISTS ix_tt_event_collaboration_audit_event
  ON tt_event_collaboration_audit(event_id, created_at);
