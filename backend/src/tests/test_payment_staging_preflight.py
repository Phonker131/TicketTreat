"""No live Stripe credentials, network or database required."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "scripts"))

import preflight_test_payments as gate


def staging() -> dict[str, str]:
    return {
        "APP_ENV": "staging",
        "STRIPE_CHECKOUT_MODE": "test",
        "STRIPE_SANDBOX_ENABLED": "true",
        "STRIPE_EMBEDDED_FINANCE_ENABLED": "true",
        "STRIPE_LIVE_CHECKOUT_APPROVED": "NO",
        "STRIPE_TEST_SECRET_KEY": "rk_test_" + "a" * 28,
        "STRIPE_TEST_PUBLISHABLE_KEY": "pk_test_" + "b" * 28,
        "STRIPE_CONNECT_TEST_WEBHOOK_SECRET": "whsec_" + "c" * 28,
        "STRIPE_PUBLIC_WEB_ORIGIN": "https://staging.example.test",
        "STRIPE_TEST_MERCHANT_ACCOUNT_ID": "acct_TEST123456789",
        "DATABASE_URL": "postgresql://someone:very-secret@db.invalid/staging",
    }


class PaymentStagingPreflightTests(unittest.TestCase):
    def test_isolated_sandbox_configuration(self):
        result = gate.config_checks(staging())
        self.assertTrue(all(item["status"] == "pass" for item in result), result)

    def test_live_secrets_and_production_domain_block_payment_test(self):
        for changes in (
            {"APP_ENV": "production"},
            {"STRIPE_CHECKOUT_MODE": "live"},
            {"STRIPE_SANDBOX_ENABLED": "false"},
            {"STRIPE_EMBEDDED_FINANCE_ENABLED": "false"},
            {"STRIPE_LIVE_CHECKOUT_APPROVED": "YES"},
            {"STRIPE_LIVE_SECRET_KEY": "sk_live_" + "x" * 32},
            {"STRIPE_TEST_SECRET_KEY": "sk_live_" + "x" * 32},
            {"STRIPE_TEST_PUBLISHABLE_KEY": "pk_live_" + "x" * 32},
            {"STRIPE_CONNECT_TEST_WEBHOOK_SECRET": ""},
            {"STRIPE_PUBLIC_WEB_ORIGIN": "https://tickettreat.eu"},
            {"STRIPE_PUBLIC_WEB_ORIGIN": "http://staging.example.test"},
            {"STRIPE_PUBLIC_WEB_ORIGIN": "https://user:pass@staging.example.test"},
            {"STRIPE_PUBLIC_WEB_ORIGIN": "https://staging.example.test/sneaky"},
            {"DATABASE_URL": "sqlite:///local"},
        ):
            with self.subTest(changes=next(iter(changes))):
                env = staging() | changes
                self.assertFalse(all(x["status"] == "pass" for x in gate.config_checks(env)))

    def test_report_never_includes_secrets_or_claims_payment_passed(self):
        env = staging()
        env["STRIPE_LIVE_SECRET_KEY"] = "sk_live_SUPERSECRET1234567890"
        report = gate.evaluate(env)
        self.assertFalse(report["automated_checks_passed"])
        self.assertFalse(report["test_payment_end_to_end_passed"])
        self.assertIn("manual_required", {c["status"] for c in report["checks"]})
        self.assertIn("not_checked", {c["status"] for c in report["checks"]})
        self.assertNotIn("SUPERSECRET", str(report))
        self.assertNotIn("very-secret", str(report))
        self.assertNotIn("staging.example.test", str(report))

    def test_all_checks_demand_both_database_and_provider_read_only_audits(self):
        with patch.object(gate, "schema_checks", return_value=[gate.check("db", True, "")]) as db, \
             patch.object(gate, "provider_checks", return_value=[gate.check("seller", True, "")]) as provider, \
             patch.object(gate, "webhook_checks", return_value=[gate.check("webhook", True, "")]) as webhook:
            self.assertFalse(gate.evaluate(staging())["automated_checks_passed"])
            result = gate.evaluate(staging(), check_db=True, check_provider=True, check_webhook=True)
            self.assertTrue(result["automated_checks_passed"])
            self.assertFalse(result["test_payment_end_to_end_passed"])
            db.assert_called_once()
            provider.assert_called_once()
            webhook.assert_called_once()

    def test_webhook_check_requires_exact_enabled_test_connect_endpoint(self):
        env = staging() | {"STRIPE_TEST_API_ORIGIN":"https://qa-api.example.invalid"}
        row={"url":"https://qa-api.example.invalid/demo/stripe/connect/webhook",
             "livemode":False,"status":"enabled","application":"ca_test",
             "enabled_events":sorted(gate.REQUIRED_CONNECT_EVENTS)}
        with patch("requests.get") as get:
            get.return_value.json.return_value={"data":[row],"has_more":False}
            self.assertEqual(gate.webhook_checks(env)[0]["status"],"pass")
            for changes in ({"livemode":True},{"status":"disabled"},{"application":None},
                            {"enabled_events":["checkout.session.completed"]},{"url":"https://tickettreat.eu/demo/stripe/connect/webhook"}):
                get.return_value.json.return_value={"data":[row|changes],"has_more":False}
                self.assertEqual(gate.webhook_checks(env)[0]["status"],"fail")
            get.return_value.json.return_value={"data":[row,row],"has_more":False}
            self.assertEqual(gate.webhook_checks(env)[0]["status"],"fail")
        with patch("requests.get") as get:
            self.assertEqual(gate.webhook_checks(env|{"STRIPE_TEST_API_ORIGIN":"https://tickettreat.eu"})[0]["status"],"fail")
            get.assert_not_called()

    def test_failed_configuration_does_not_connect_to_stripe_or_database(self):
        env = staging() | {"STRIPE_CHECKOUT_MODE": "live"}
        with patch.object(gate, "schema_checks") as db, \
             patch.object(gate, "provider_checks") as provider:
            result = gate.evaluate(env, check_db=True, check_provider=True)
            self.assertFalse(result["automated_checks_passed"])
            db.assert_not_called()
            provider.assert_not_called()

    def test_provider_requires_valid_account_and_active_capabilities(self):
        import demo_stripe_provider

        with patch.object(demo_stripe_provider, "account_ready", return_value=True) as lookup:
            passed = gate.provider_checks(staging())
            self.assertEqual(passed[0]["status"], "pass")
            lookup.assert_called_once_with("acct_TEST123456789")
        env = staging() | {"STRIPE_TEST_MERCHANT_ACCOUNT_ID": "acct_/unauthorized"}
        with patch.object(demo_stripe_provider, "account_ready") as lookup:
            self.assertEqual(gate.provider_checks(env)[0]["status"], "fail")
            lookup.assert_not_called()

    def test_finance_migration_files_and_trigger_expectations_are_explicit(self):
        for name in gate.REQUIRED_MIGRATIONS:
            self.assertTrue((gate.MIGRATIONS / name).is_file(), name)
        self.assertIn(("tt_finance_document_payloads", "tt_finance_document_payloads_immutable"),
                      gate.REQUIRED_TRIGGERS)
        self.assertEqual(gate.schema_checks("sqlite:///not-a-database"),
                         [gate.check("finance_schema", False, "postgres_database_missing")])


if __name__ == "__main__":
    unittest.main()
