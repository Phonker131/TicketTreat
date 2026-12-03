"""No-money tests for Checkout and the seller-managed Connect account model."""
from __future__ import annotations

import os
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from demo_stripe_provider import (_request, create_merchant_account, embedded_session,
                                  publishable_key)
from demo_stripe_sandbox import ExpectedCheckout, StripeSandboxError, checkout_form

OWNER = 17
ACCOUNT = "acct_orgTest0123456789"
SESSION = "cs_test_" + "q" * 30
KEY = "pk_test_" + "u" * 30
PLAN = ExpectedCheckout("a" * 32, 3, 8, OWNER, ACCOUNT, 24000, "CZK", SESSION)


class StripeEmbeddedConnectTests(unittest.TestCase):
    def test_v2_include_query_is_sent_to_provider_not_request_body(self):
        with patch.dict(os.environ, {"APP_ENV": "staging", "STRIPE_CHECKOUT_MODE": "test",
                                     "STRIPE_SANDBOX_ENABLED": "true",
                                     "STRIPE_TEST_SECRET_KEY": "rk_test_" + "a" * 30}), \
             patch("demo_stripe_provider.requests.request") as send:
            send.return_value = SimpleNamespace(status_code=200, raise_for_status=lambda: None,
                                                json=lambda: {"id": ACCOUNT})
            self.assertEqual(_request("GET", "/v2/core/accounts/" + ACCOUNT,
                                      params={"include[0]": "configuration.merchant"})["id"], ACCOUNT)
            self.assertEqual(send.call_args.kwargs["params"],
                             {"include[0]": "configuration.merchant"})
            self.assertIsNone(send.call_args.kwargs["data"])

    def test_on_site_payment_form_is_direct_charge_without_platform_fee(self):
        form = checkout_form(PLAN, "Concert", "https://tickettreat.eu", embedded=True)
        self.assertEqual(form["ui_mode"], "embedded_page")
        self.assertEqual(form["return_url"], "https://tickettreat.eu/checkout/3?checkout=returned")
        self.assertEqual(form["redirect_on_completion"], "if_required")
        self.assertRegex(form["integration_identifier"],r"^tickettreat_web_[a-z]{8}$")
        self.assertEqual(form["integration_identifier"],
                         checkout_form(PLAN,"Concert","https://tickettreat.eu",embedded=True)["integration_identifier"])
        self.assertNotIn("success_url", form)
        self.assertNotIn("payment_method_types[0]", form)
        self.assertNotIn("payment_intent_data[application_fee_amount]", form)

    def test_browser_receives_only_scoped_client_token_and_public_key(self):
        result = {"id": SESSION, "ui_mode": "embedded_page", "mode": "payment", "livemode": False,
                  "client_secret": SESSION + "_secret_" + "s" * 24}
        with patch.dict(os.environ, {"APP_ENV": "staging", "STRIPE_CHECKOUT_MODE": "test",
                                     "STRIPE_SANDBOX_ENABLED": "true"}):
            authorized = embedded_session(result, ACCOUNT, KEY)
            self.assertEqual(authorized["connected_account"], ACCOUNT)
            self.assertEqual(authorized["publishable_key"], KEY)
            # Stripe's modern Checkout secret can contain long, opaque,
            # JWT-style segments; don't reject Stripe's genuine response.
            long_secret = SESSION + "_secret_" + "a" * 140 + "." + "b" * 140 + "." + "c" * 130
            self.assertEqual(embedded_session(result | {"client_secret": long_secret},
                                              ACCOUNT, KEY)["client_secret"], long_secret)
            for fake in (result | {"ui_mode": "hosted_page"},
                         result | {"ui_mode": "embedded"},
                         result | {"client_secret": SESSION + "_secret_short"},
                         result | {"client_secret": SESSION + "_secret_" + "x" * 25 + "\n"},
                         result | {"client_secret": "cs_test_wrong12345678_secret_" + "x" * 25},
                         result | {"client_secret": "pi_secret_untrusted"},
                         result | {"livemode": True}):
                with self.assertRaises(StripeSandboxError):
                    embedded_session(fake, ACCOUNT, KEY)

    def test_v2_account_requires_merchant_and_stripe_managed_responsibilities(self):
        with patch.dict(os.environ, {"APP_ENV": "staging", "STRIPE_CHECKOUT_MODE": "test",
                                     "STRIPE_SANDBOX_ENABLED": "true",
                                     "STRIPE_TEST_SECRET_KEY": "sk_test_" + "a" * 30}), \
             patch("demo_stripe_provider.requests.post") as submit:
            submit.return_value = SimpleNamespace(status_code=200, raise_for_status=lambda: None,
                                                   json=lambda: {"id": ACCOUNT})
            result = create_merchant_account(country="CZ", entity_type="individual",
                email="organizer@example.test", name="Organizer", owner_id=OWNER,
                dashboard="full")
            self.assertEqual(result, ACCOUNT)
            args = submit.call_args.kwargs
            self.assertEqual(args["json"]["dashboard"], "full")
            self.assertEqual(args["json"]["configuration"]["merchant"]["capabilities"]["card_payments"],
                             {"requested": True})
            self.assertEqual(args["json"]["defaults"]["responsibilities"],
                             {"fees_collector": "stripe", "losses_collector": "stripe"})
            self.assertIn("Idempotency-Key", args["headers"])
            self.assertNotIn("transfer_data", str(args["json"]))
        with self.assertRaises(StripeSandboxError):
            create_merchant_account(country="US", entity_type="individual",
                email="organizer@example.test", name="Organizer", owner_id=OWNER,
                dashboard="none")
        with self.assertRaises(StripeSandboxError):
            create_merchant_account(country="CZ", entity_type="individual",
                email="organizer@example.test", name="Organizer", owner_id=OWNER,
                dashboard="express")


if __name__ == "__main__":
    unittest.main()
