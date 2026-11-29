"""Production auth must fail closed on missing/misconfigured environments."""
import os
import unittest
from unittest.mock import patch

from demo_security_mode import security_enabled, validate_app_env


class SecurityModeTests(unittest.TestCase):
    def test_missing_environment_cannot_boot(self):
        with patch.dict(os.environ, {"APP_ENV": ""}):
            with self.assertRaises(RuntimeError):
                validate_app_env()
            self.assertTrue(security_enabled())

    def test_staging_and_production_enable_security(self):
        for environment in ("production", "staging", "test"):
            with self.subTest(environment=environment):
                with patch.dict(os.environ, {"APP_ENV": environment, "ALLOW_INSECURE_LOCAL_MODE": "true"}):
                    validate_app_env()
                    self.assertTrue(security_enabled())

    def test_development_requires_second_explicit_opt_in(self):
        with patch.dict(os.environ, {"APP_ENV": "development", "ALLOW_INSECURE_LOCAL_MODE": ""}):
            validate_app_env()
            self.assertTrue(security_enabled())
        with patch.dict(os.environ, {"APP_ENV": "development", "ALLOW_INSECURE_LOCAL_MODE": "true"}):
            self.assertFalse(security_enabled())
