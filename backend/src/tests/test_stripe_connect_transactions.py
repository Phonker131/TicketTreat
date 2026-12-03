"""Offline Connect transaction security contracts. No Stripe API key required."""
from __future__ import annotations

import os
import hashlib
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from demo_stripe_sandbox import (ExpectedCheckout, StripeSandboxError,
                                  checkout_form, verified_refund_delta,
                                  validate_paid_session)
from demo_stripe_provider import account_ready, create_session, mode, retrieve_dispute, payout_destination_ready

ACCOUNT = "acct_sellerTest0123456789"
ATTEMPT = "f" * 32
SESSION = "cs_test_" + "z" * 30
PLAN = ExpectedCheckout(ATTEMPT, 10, 12, 14, ACCOUNT, 12990, "CZK", SESSION)


class StripeConnectTransactions(unittest.TestCase):
    def test_dispute_lookup_is_scoped_to_connected_seller(self):
        with patch("demo_stripe_provider._request", return_value={"id": "dp_12345678"}) as req:
            self.assertEqual(retrieve_dispute(ACCOUNT, "dp_12345678")["id"], "dp_12345678")
            req.assert_called_once_with("GET", "/v1/disputes/dp_12345678", account=ACCOUNT)
            for invalid in ("", "../bad", "dp_%2F", "ch_12345678"):
                with self.subTest(invalid=invalid), self.assertRaises(StripeSandboxError):
                    retrieve_dispute(ACCOUNT, invalid)
    def test_runtime_feature_gate_is_off_without_explicit_decision(self):
        with patch.dict(os.environ, {"STRIPE_CHECKOUT_MODE": "disabled"}):
            self.assertEqual(mode(), "disabled")
        for setting in ({"APP_ENV": "production", "STRIPE_CHECKOUT_MODE": "test",
                         "STRIPE_SANDBOX_ENABLED": "true"},
                        {"APP_ENV": "staging", "STRIPE_CHECKOUT_MODE": "live",
                         "STRIPE_LIVE_CHECKOUT_APPROVED": "YES"},
                        {"APP_ENV": "production", "STRIPE_CHECKOUT_MODE": "live",
                         "STRIPE_LIVE_CHECKOUT_APPROVED": "NO"}):
            with self.subTest(setting=setting), patch.dict(os.environ, setting):
                with self.assertRaises(StripeSandboxError):
                    mode()

    def test_provider_account_must_be_verified_and_capable(self):
        ready = {"id": ACCOUNT, "livemode": False, "dashboard": "full", "closed": False,
                 "defaults": {"responsibilities": {"fees_collector": "stripe", "losses_collector": "stripe", "requirements_collector": "stripe"}},
                 "configuration": {"merchant":
            {"capabilities": {"card_payments": {"status": "active"},
                              "stripe_balance": {"payouts": {"status": "active"}}}}}}
        with patch.dict(os.environ, {"STRIPE_CHECKOUT_MODE": "test",
                                     "STRIPE_SANDBOX_ENABLED": "true", "APP_ENV": "staging"}), \
             patch("demo_stripe_provider._request", return_value=ready) as get:
            self.assertTrue(account_ready(ACCOUNT))
            get.assert_called_once_with("GET", "/v2/core/accounts/" + ACCOUNT,
                                        params={"include[0]": "configuration.merchant", "include[1]": "defaults"})
            for bad in (ready | {"id": "acct_wrong"}, ready | {"livemode": True},
                        ready | {"defaults": {}}, ready | {"defaults": None},
                        ready | {"dashboard": "express"}, ready | {"livemode": None},
                        ready | {"closed": True}, ready | {"closed": None},
                        ready | {"configuration": []}, ready | {"defaults": {"responsibilities": []}},
                        ready | {"defaults": {"responsibilities": {"fees_collector": "stripe", "losses_collector": "stripe", "requirements_collector": "application"}}},
                        ready | {"defaults": {"responsibilities": {"fees_collector": "stripe", "losses_collector": "application"}}},
                        ready | {"defaults": {"responsibilities": {"fees_collector": "application", "losses_collector": "stripe"}}},
                        {"id": ACCOUNT, "configuration": {}},
                        {"id": ACCOUNT, "configuration": {"merchant": {"capabilities":
                            {"card_payments": {"status": "pending"}}}}}):
                get.return_value = bad
                self.assertFalse(account_ready(ACCOUNT))
            get.return_value = {"id": ACCOUNT, "configuration": {}}
            self.assertFalse(account_ready(ACCOUNT))

    def test_live_payout_pin_rejects_replaced_bank_or_added_destination(self):
        bank = {"id":"ba_approved12345678","object":"bank_account",
                "fingerprint":"fingerprint123456","country":"CZ","currency":"czk",
                "default_for_currency":True,"status":"verified","account":ACCOUNT}
        digest = hashlib.sha256(f"{ACCOUNT}|{bank['id']}|{bank['fingerprint']}|CZ|czk".encode()).hexdigest()
        good = {"object":"list","has_more":False,"data":[bank]}
        settings = {"APP_ENV":"production","STRIPE_CHECKOUT_MODE":"live",
                    "STRIPE_LIVE_CHECKOUT_APPROVED":"YES",
                    "STRIPE_PILOT_CONNECTED_ACCOUNT":ACCOUNT,"STRIPE_PILOT_PAYOUT_SHA256":digest}
        with patch.dict(os.environ, settings), patch("demo_stripe_provider._request",return_value=good) as call:
            self.assertTrue(payout_destination_ready(ACCOUNT))
            call.assert_called_once_with("GET","/v1/accounts/"+ACCOUNT+"/external_accounts",params={"limit":100})
            self.assertFalse(payout_destination_ready("acct_wrong123456789"))
            for changes in ({"fingerprint":"different123456"}, {"id":"ba_replaced123456"},
                            {"currency":"eur"}, {"default_for_currency":False},
                            {"status":"errored"}, {"country":"US"}, {"account":"acct_wrong123456789"},
                            {"fingerprint":None}):
                call.return_value = good | {"data":[bank | changes]}
                self.assertFalse(payout_destination_ready(ACCOUNT), changes)
            for changed in (good | {"has_more":True}, good | {"data":[]},
                            good | {"data":[bank,{"id":"card_new123456","object":"card"}]}):
                call.return_value = changed
                self.assertFalse(payout_destination_ready(ACCOUNT))
            call.side_effect = StripeSandboxError("stripe_provider_unavailable")
            self.assertFalse(payout_destination_ready(ACCOUNT))
        with patch.dict(os.environ,settings | {"STRIPE_PILOT_PAYOUT_SHA256":""}):
            self.assertFalse(payout_destination_ready(ACCOUNT))

    def test_sessions_derive_amount_seller_origin_and_idempotency(self):
        with patch.dict(os.environ, {"STRIPE_CHECKOUT_MODE": "test",
                                     "STRIPE_SANDBOX_ENABLED": "true", "APP_ENV": "staging"}), \
             patch("demo_stripe_provider._request", return_value={
                 "id": SESSION, "client_secret": SESSION + "_secret_" + "a" * 30,
                 "ui_mode": "embedded_page", "mode": "payment", "livemode": False}) as submit, \
             patch("demo_stripe_provider.publishable_key", return_value="pk_test_" + "k" * 28):
            result = create_session(PLAN, title="Festival", web_origin="https://tickettreat.eu",
                                    expires_at=4102444800)
            self.assertEqual(result["id"], SESSION)
            self.assertEqual(result["connected_account"], ACCOUNT)
            args = submit.call_args
            self.assertEqual(args.kwargs["account"], ACCOUNT)
            self.assertEqual(args.kwargs["idempotency_key"], "tt-checkout-v1-" + ATTEMPT)
            self.assertEqual(args.kwargs["data"]["expires_at"], "4102444800")
            self.assertEqual(args.kwargs["data"]["line_items[0][price_data][unit_amount]"], "12990")
            self.assertEqual(args.kwargs["data"]["ui_mode"], "embedded_page")
            self.assertNotIn("payment_method_types[0]", args.kwargs["data"])
            self.assertFalse(any("application_fee" in key for key in args.kwargs["data"]))

    def test_refund_amounts_must_be_verified_and_cumulative(self):
        charge = {"id": "ch_abc", "object": "charge", "livemode": False,
                  "currency": "czk", "payment_intent": "pi_expected",
                  "amount": 12990, "amount_refunded": 3000}
        delta, full = verified_refund_delta(charge, charge_id="ch_abc",
                                            payment_intent_id="pi_expected",
                                            expected=PLAN, previous_refunded=1000)
        self.assertEqual((delta, full), (2000, False))
        self.assertEqual(verified_refund_delta(charge | {"amount_refunded": 12990},
            charge_id="ch_abc", payment_intent_id="pi_expected", expected=PLAN,
            previous_refunded=3000), (9990, True))
        for corrupted in ({"amount": 1}, {"livemode": True}, {"currency": "eur"},
                          {"payment_intent": "pi_wrong"}, {"amount_refunded": 12991}):
            with self.subTest(corrupted=corrupted), self.assertRaises(StripeSandboxError):
                verified_refund_delta(charge | corrupted, charge_id="ch_abc",
                                      payment_intent_id="pi_expected", expected=PLAN,
                                      previous_refunded=0)
        with self.assertRaises(StripeSandboxError):
            verified_refund_delta(charge, charge_id="ch_abc",
                                  payment_intent_id="pi_expected", expected=PLAN,
                                  previous_refunded=9000)

    def test_session_expiry_prevents_unbounded_reserved_seats(self):
        with self.assertRaises(StripeSandboxError):
            checkout_form(PLAN, "Event", "https://tickettreat.eu", expires_at=1)


if __name__ == "__main__":
    unittest.main()
