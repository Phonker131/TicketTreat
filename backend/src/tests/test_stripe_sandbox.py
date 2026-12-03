"""Offline Stripe Connect contract tests: no keys, network or real charges."""
import hashlib
import hmac
import json
import os
import unittest
import time
from types import SimpleNamespace
from unittest.mock import patch

from demo_stripe_sandbox import (
    ExpectedCheckout, StripeSandboxError, checkout_form, create_test_session,
    exact_minor_units, retrieve_test_session, validate_paid_session,
    verify_connect_webhook,
)
from demo_ticket_payment import entry_eligible


ACCOUNT = "acct_testOrganizr012345"
ATTEMPT = "a" * 32
SESSION = "cs_test_" + "b" * 24


def plan():
    return ExpectedCheckout(ATTEMPT, 11, 22, 33, ACCOUNT, 16990, "CZK", SESSION)


def paid_session():
    return {"id": SESSION, "object": "checkout.session", "livemode": False,
            "mode": "payment", "status": "complete", "payment_status": "paid",
            "client_reference_id": ATTEMPT, "currency": "czk", "amount_total": 16990,
            "payment_intent": "pi_abcdef0123456789", "metadata": {
                "tt_attempt": ATTEMPT, "tt_event": "11", "tt_owner": "33", "tt_guest": "22"}}


def event():
    return {"id": "evt_987654321", "account": ACCOUNT, "livemode": False,
            "type": "checkout.session.completed", "data": {"object": {"id": SESSION}}}


def sign(data, secret, stamp):
    digest = hmac.new(secret.encode(), str(stamp).encode() + b"." + data,
                      hashlib.sha256).hexdigest()
    return f"t={stamp},v1={digest}"


class StripeSandboxUnitTests(unittest.TestCase):
    def test_exact_amount_never_silently_rounds_or_accepts_unknown_currency(self):
        self.assertEqual(exact_minor_units("169.90", "CZK"), 16990)
        for amount, currency in [(169.9, "CZK"), ("1.001", "CZK"),
                                 ("NaN", "EUR"), ("Infinity", "CZK"),
                                 ("-1", "CZK"), ("0", "EUR"),
                                 ("10.00", "USD"), (True, "CZK")]:
            with self.subTest(amount=amount, currency=currency), self.assertRaises(StripeSandboxError):
                exact_minor_units(amount, currency)

    def test_direct_charge_has_no_platform_fee_or_client_controlled_seller(self):
        form = checkout_form(plan(), "Test Event", "https://tickettreat.eu")
        self.assertEqual(form["line_items[0][price_data][unit_amount]"], "16990")
        self.assertEqual(form["metadata[tt_owner]"], "33")
        self.assertEqual(form["client_reference_id"], ATTEMPT)
        self.assertEqual(form["success_url"], "https://tickettreat.eu/tickets?checkout=pending")
        self.assertFalse(any("application_fee" in key for key in form))
        for origin in ["http://tickettreat.eu", "https://user@tickettreat.eu",
                       "https://tickettreat.eu/pay?next=x"]:
            with self.subTest(origin=origin):
                with self.assertRaises(StripeSandboxError):
                    checkout_form(plan(), "Event", origin)

    def test_disabled_by_default_and_always_disabled_in_production(self):
        with patch.dict(os.environ, {"APP_ENV": "development", "STRIPE_SANDBOX_ENABLED": "",
                                     "STRIPE_TEST_SECRET_KEY": "sk_test_abcdefghijklmnopqrstuvwxyz"}):
            with self.assertRaisesRegex(StripeSandboxError, "stripe_sandbox_disabled"):
                create_test_session(plan(), title="Event", web_origin="https://tickettreat.eu")
        with patch.dict(os.environ, {"APP_ENV": "production", "STRIPE_SANDBOX_ENABLED": "true",
                                     "STRIPE_TEST_SECRET_KEY": "sk_test_abcdefghijklmnopqrstuvwxyz"}):
            with self.assertRaisesRegex(StripeSandboxError, "sandbox_unavailable_in_production"):
                create_test_session(plan(), title="Event", web_origin="https://tickettreat.eu")

    @patch("demo_stripe_sandbox.requests.post")
    def test_stripe_post_uses_connected_account_test_key_and_idempotency(self, request):
        request.return_value = SimpleNamespace(
            raise_for_status=lambda: None,
            json=lambda: {"id": SESSION, "url": "https://checkout.stripe.com/c/pay/example",
                          "mode": "payment", "livemode": False})
        with patch.dict(os.environ, {"APP_ENV": "development", "STRIPE_SANDBOX_ENABLED": "true",
                                     "STRIPE_TEST_SECRET_KEY": "sk_test_abcdefghijklmnopqrstuvwxyz"}):
            result = create_test_session(plan(), title="Event", web_origin="https://tickettreat.eu")
        self.assertEqual(result["id"], SESSION)
        headers = request.call_args.kwargs["headers"]
        self.assertEqual(headers["Stripe-Account"], ACCOUNT)
        self.assertEqual(headers["Idempotency-Key"], "tt-sandbox-" + ATTEMPT)
        self.assertTrue(headers["Authorization"].startswith("Bearer sk_test_"))
        self.assertNotIn("application_fee_amount", str(request.call_args.kwargs["data"]))

    @patch("demo_stripe_sandbox.requests.get")
    def test_reconciliation_retrieves_from_connected_account(self, request):
        request.return_value = SimpleNamespace(raise_for_status=lambda: None,
                                                json=paid_session)
        with patch.dict(os.environ, {"APP_ENV": "development", "STRIPE_SANDBOX_ENABLED": "true",
                                     "STRIPE_TEST_SECRET_KEY": "sk_test_abcdefghijklmnopqrstuvwxyz"}):
            result = retrieve_test_session(plan())
        self.assertEqual(result["id"], SESSION)
        self.assertEqual(request.call_args.kwargs["headers"]["Stripe-Account"], ACCOUNT)

    def test_signed_webhook_rejects_tampering_replay_and_live_events(self):
        stamp = int(time.time())
        secret = "whsec_abcdefghijklmnopqrstuvwxyz"
        payload = json.dumps(event(), sort_keys=True).encode()
        signed = sign(payload, secret, stamp)
        self.assertEqual(verify_connect_webhook(payload, signed, secret, now=stamp)["account"], ACCOUNT)
        for modified, signature, ts in [(payload + b" ", signed, stamp),
                                        (payload, signed, stamp + 301),
                                        (payload, "t=1,v1=00", stamp)]:
            with self.subTest(signature=signature), self.assertRaises(StripeSandboxError):
                verify_connect_webhook(modified, signature, secret, now=ts)
        live = {**event(), "livemode": True}
        body = json.dumps(live).encode()
        with self.assertRaisesRegex(StripeSandboxError, "invalid_connect_event"):
            verify_connect_webhook(body, sign(body, secret, stamp), secret, now=stamp)

    def test_only_exact_paid_session_can_authorize_future_ticket(self):
        validate_paid_session(event(), paid_session(), plan())
        for field, invalid in [("amount_total", 16890), ("currency", "eur"),
                               ("payment_status", "unpaid"), ("livemode", True),
                               ("status", "open"), ("client_reference_id", "x"),
                               ("payment_intent", None), ("amount_total", True)]:
            with self.subTest(field=field), self.assertRaises(StripeSandboxError):
                validate_paid_session(event(), {**paid_session(), field: invalid}, plan())
        with self.assertRaises(StripeSandboxError):
            validate_paid_session({**event(), "account": "acct_attacker123"}, paid_session(), plan())
        wrong_metadata = {**paid_session(), "metadata": {**paid_session()["metadata"], "tt_guest": "44"}}
        with self.assertRaises(StripeSandboxError):
            validate_paid_session(event(), wrong_metadata, plan())

    @patch.dict("os.environ", {"STRIPE_PILOT_EVENT_ID": "41"})
    def test_admission_never_accepts_unverified_registration_only_qr(self):
        free = SimpleNamespace(price="0", is_cancelled=False)
        paid = SimpleNamespace(id=41, price="169.90", is_cancelled=False)
        ticket = SimpleNamespace(ticket_status="active", payment_status="not_collected",
                                 payment_provider="registration_only")
        self.assertFalse(entry_eligible(ticket, paid))
        self.assertFalse(entry_eligible(ticket, free))
        ticket.payment_status = "not_required"
        self.assertTrue(entry_eligible(ticket, free))
        self.assertFalse(entry_eligible(ticket, paid))
        ticket.payment_status = "paid"
        self.assertTrue(entry_eligible(ticket, free))
        ticket.payment_provider = "organizer_direct"
        self.assertFalse(entry_eligible(ticket, paid))
        ticket.payment_provider = "stripe_connect"
        self.assertTrue(entry_eligible(ticket, paid))
        paid.is_cancelled = True
        self.assertFalse(entry_eligible(ticket, paid))


if __name__ == "__main__":
    unittest.main()
