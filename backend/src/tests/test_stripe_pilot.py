"""Offline regression cases for the first live pilot policy; no Stripe calls."""
from datetime import datetime, timezone
import unittest
from demo_stripe_pilot import config, scope, budget

ENV = {
    "STRIPE_PILOT_NEW_SALES": "YES",
    "STRIPE_PILOT_EVENT_ID": "41", "STRIPE_PILOT_OWNER_ID": "7",
    "STRIPE_PILOT_CONNECTED_ACCOUNT": "acct_sellerTest0123456789",
    "STRIPE_PILOT_SELLER_ICO": "00177041",
    "STRIPE_PILOT_SELLER_NAME": "Example Seller s.r.o.",
    "STRIPE_PILOT_SELLER_ADDRESS": "Example address, Prague",
    "STRIPE_PILOT_CLAIMS_EMAIL": "seller@example.invalid",
    "STRIPE_PILOT_MAX_TICKET_MINOR": "50000",
    "STRIPE_PILOT_MAX_ATTEMPTS": "20",
    "STRIPE_PILOT_MAX_TOTAL_MINOR": "1000000",
    "STRIPE_PILOT_CLOSES_AT": "2030-01-02T00:00:00Z",
}
MATCH = dict(event_id=41, owner_id=7, account=ENV["STRIPE_PILOT_CONNECTED_ACCOUNT"],
             ico=ENV["STRIPE_PILOT_SELLER_ICO"], legal_name=ENV["STRIPE_PILOT_SELLER_NAME"],
             now=datetime(2030, 1, 1, tzinfo=timezone.utc))


class PilotTests(unittest.TestCase):
    def test_disabled_missing_and_invalid_configuration(self):
        self.assertIsNone(config({}))
        for key in ENV:
            with self.subTest(key=key):
                self.assertIsNone(config({k:v for k,v in ENV.items() if k != key}))
        for override in ({"STRIPE_PILOT_NEW_SALES":"NO"},
                         {"STRIPE_PILOT_EVENT_ID":"41,42"},
                         {"STRIPE_PILOT_MAX_ATTEMPTS":"0"},
                         {"STRIPE_PILOT_CLOSES_AT":"2030-01-02T00:00:00"},
                         {"STRIPE_PILOT_MAX_TOTAL_MINOR":"100"}):
            self.assertIsNone(config(ENV | override))

    def test_exact_identity_event_and_deadline(self):
        p = config(ENV)
        self.assertTrue(scope(p, **MATCH))
        for override in ({"event_id":42}, {"owner_id":8}, {"ico":"12345678"},
                         {"legal_name":"Other seller"},
                         {"account":"acct_different0123456789"},
                         {"now":datetime(2030,1,2,tzinfo=timezone.utc)}):
            self.assertFalse(scope(p, **(MATCH | override)))
        self.assertFalse(scope(None, **MATCH))

    def test_lifetime_limits(self):
        p = config(ENV)
        args = dict(amount_minor=50000,currency="CZK",attempts=19,committed_minor=950000)
        self.assertTrue(budget(p, **args))
        for override in ({"attempts":20},{"committed_minor":950001},
                         {"amount_minor":50001},{"currency":"EUR"},
                         {"amount_minor":True},{"committed_minor":-1}):
            self.assertFalse(budget(p, **(args | override)))


if __name__ == "__main__":
    unittest.main()
