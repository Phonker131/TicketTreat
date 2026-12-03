"""The financial QA convenience must fail closed outside its one sandbox."""
import os
import unittest
from unittest.mock import patch

from demo_qa_access import QA_ENVIRONMENT_ID, QA_PROJECT_ID, qa_relaxed_auth


QA_ENV = {
    "QA_RELAXED_AUTH": "true",
    "APP_ENV": "staging",
    "RAILWAY_PROJECT_ID": QA_PROJECT_ID,
    "RAILWAY_ENVIRONMENT_ID": QA_ENVIRONMENT_ID,
    "RAILWAY_ENVIRONMENT_NAME": "qa",
    "STRIPE_CHECKOUT_MODE": "test",
    "STRIPE_SANDBOX_ENABLED": "true",
    "STRIPE_LIVE_CHECKOUT_APPROVED": "NO",
}


class TestQARelaxedAuth(unittest.TestCase):
    def test_only_explicit_test_environment_accepts_flag(self):
        with patch.dict(os.environ, QA_ENV):
            self.assertTrue(qa_relaxed_auth())

    def test_every_guard_fails_closed(self):
        rejects = {
            "QA_RELAXED_AUTH": "false",
            "APP_ENV": "production",
            "RAILWAY_PROJECT_ID": "another-project",
            "RAILWAY_ENVIRONMENT_ID": "production-environment",
            "RAILWAY_ENVIRONMENT_NAME": "production",
            "STRIPE_CHECKOUT_MODE": "live",
            "STRIPE_SANDBOX_ENABLED": "false",
            "STRIPE_LIVE_CHECKOUT_APPROVED": "YES",
        }
        for key, unsafe_value in rejects.items():
            with self.subTest(key=key), patch.dict(os.environ, {**QA_ENV, key: unsafe_value}):
                self.assertFalse(qa_relaxed_auth())

    def test_missing_flag_denies(self):
        with patch.dict(os.environ, QA_ENV):
            os.environ.pop("QA_RELAXED_AUTH", None)
            self.assertFalse(qa_relaxed_auth())


if __name__ == "__main__":
    unittest.main()
