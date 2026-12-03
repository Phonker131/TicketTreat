ALTER TABLE tt_stripe_checkout_attempts ADD COLUMN IF NOT EXISTS buyer_terms_snapshot_json TEXT;
CREATE OR REPLACE FUNCTION tt_buyer_terms_snapshot_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF NEW.buyer_terms_snapshot_json IS DISTINCT FROM OLD.buyer_terms_snapshot_json THEN
  RAISE EXCEPTION 'buyer_terms_snapshot_immutable';
 END IF;
 RETURN NEW;
END; $$;
DROP TRIGGER IF EXISTS tt_buyer_terms_snapshot_guard_trigger ON tt_stripe_checkout_attempts;
CREATE TRIGGER tt_buyer_terms_snapshot_guard_trigger BEFORE UPDATE ON tt_stripe_checkout_attempts
 FOR EACH ROW EXECUTE FUNCTION tt_buyer_terms_snapshot_guard();
