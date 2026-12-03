-- Historical order identity is immutable once the server reserves a checkout.
-- Old sandbox attempts may have NULL snapshots; never fabricate live evidence.
ALTER TABLE tt_stripe_checkout_attempts ADD COLUMN IF NOT EXISTS seller_snapshot_json TEXT;
CREATE OR REPLACE FUNCTION tt_stripe_attempt_identity_guard() RETURNS trigger AS $$
BEGIN
  IF TG_OP = 'DELETE' THEN
    RAISE EXCEPTION 'stripe_attempt_history_immutable';
  END IF;
  IF NEW.attempt_id IS DISTINCT FROM OLD.attempt_id
     OR NEW.event_id IS DISTINCT FROM OLD.event_id
     OR NEW.guest_id IS DISTINCT FROM OLD.guest_id
     OR NEW.owner_account_id IS DISTINCT FROM OLD.owner_account_id
     OR NEW.connected_account IS DISTINCT FROM OLD.connected_account
     OR NEW.amount_minor IS DISTINCT FROM OLD.amount_minor
     OR NEW.currency IS DISTINCT FROM OLD.currency
     OR NEW.seller_snapshot_json IS DISTINCT FROM OLD.seller_snapshot_json
     OR NEW.created_at IS DISTINCT FROM OLD.created_at
     OR NEW.expires_at IS DISTINCT FROM OLD.expires_at
     OR (OLD.session_id IS NOT NULL AND NEW.session_id IS DISTINCT FROM OLD.session_id)
     OR (OLD.payment_intent_id IS NOT NULL AND NEW.payment_intent_id IS DISTINCT FROM OLD.payment_intent_id) THEN
    RAISE EXCEPTION 'stripe_attempt_identity_immutable';
  END IF;
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;
DROP TRIGGER IF EXISTS tt_stripe_attempt_identity_protection ON tt_stripe_checkout_attempts;
CREATE TRIGGER tt_stripe_attempt_identity_protection BEFORE UPDATE OR DELETE
ON tt_stripe_checkout_attempts FOR EACH ROW EXECUTE FUNCTION tt_stripe_attempt_identity_guard();
