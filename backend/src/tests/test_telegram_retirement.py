"""Retirement flags, explicit internal allowlist and bilingual migration copy."""
import os
import unittest
from unittest.mock import patch, MagicMock
from demo_telegram_retirement import (public_disabled, notice_enabled, internal_ids,
    require_public_telegram, retirement_message, internal_recipient)
from fastapi import HTTPException


class TelegramRetirementTests(unittest.TestCase):
    def test_default_preserves_existing_service(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertFalse(public_disabled())
            self.assertFalse(notice_enabled())
            self.assertEqual(internal_ids(), set())
            require_public_telegram()

    def test_notice_phase_does_not_disable_public_login(self):
        with patch.dict(os.environ, {"TELEGRAM_RETIREMENT_NOTICE": "true"}, clear=True):
            self.assertTrue(notice_enabled())
            self.assertFalse(public_disabled())
            require_public_telegram()

    def test_final_closure_blocks_public_login(self):
        with patch.dict(os.environ, {"TELEGRAM_PUBLIC_DISABLED": "true"}, clear=True):
            with self.assertRaises(HTTPException) as ctx:
                require_public_telegram()
            self.assertEqual(ctx.exception.status_code, 410)

    def test_allowlist_requires_exactly_two_valid_distinct_ids(self):
        for value in ("", "1", "1,1", "1,2,3", "-1,2", "1,abc"):
            with patch.dict(os.environ, {"TELEGRAM_INTERNAL_IDS": value}, clear=True):
                self.assertEqual(internal_ids(), set())
        with patch.dict(os.environ, {"TELEGRAM_INTERNAL_IDS": "123,456"}, clear=True):
            self.assertEqual(internal_ids(), {123,456})
            self.assertFalse(internal_recipient(MagicMock(), 789))

    def test_notice_points_to_canonical_website(self):
        for locale in ("en", "cs", "ru"):
            text, keyboard = retirement_message(locale)
            self.assertTrue(text)
            self.assertEqual(keyboard["inline_keyboard"][0][0]["url"], "https://tickettreat.eu")
            self.assertEqual(keyboard["inline_keyboard"][1][0]["url"], "https://tickettreat.eu/login?telegram_migration=1")


    def test_migration_only_closes_public_channels_without_disabling_identity_proof(self):
        from demo_telegram_retirement import public_channels_disabled, require_public_booking
        with patch.dict(os.environ, {"TELEGRAM_MIGRATION_ONLY": "true"}, clear=True):
            self.assertTrue(public_channels_disabled())
            self.assertFalse(public_disabled())
            require_public_telegram()
            with self.assertRaises(HTTPException) as ctx:
                require_public_booking()
            self.assertEqual(ctx.exception.status_code, 410)


    def test_migration_only_rejects_unknown_telegram_identity(self):
        from demo_telegram_retirement import require_migration_identity
        from types import SimpleNamespace
        with patch.dict(os.environ, {"TELEGRAM_MIGRATION_ONLY": "true"}, clear=True):
            db = MagicMock()
            db.query.return_value.filter.return_value.first.return_value = None
            main = SimpleNamespace(User=MagicMock())
            with self.assertRaises(HTTPException) as ctx:
                require_migration_identity(db, main, 123)
            self.assertEqual(ctx.exception.status_code, 410)
            db.query.return_value.filter.return_value.first.return_value = (123,)
            require_migration_identity(db, main, 123)


    def test_notice_readiness_requires_migration_page_and_oidc(self):
        from demo_telegram_retirement import migration_frontend_ready, MIGRATION_READY_URL
        with patch.dict(os.environ, {"TELEGRAM_MIGRATION_ONLY": "true"}, clear=True):
            with patch("demo_telegram_oidc.credentials", return_value=("1","secret","https://tickettreat.eu/api/auth/telegram/callback")):
                with patch("demo_telegram_retirement.urllib.request.urlopen") as call:
                    response = call.return_value.__enter__.return_value
                    response.geturl.return_value = MIGRATION_READY_URL
                    response.status = 200
                    response.read.return_value = b'{"telegram_migration_ready":true,"version":1}'
                    self.assertTrue(migration_frontend_ready())
                    response.read.return_value = b'{"telegram_migration_ready":false,"version":1}'
                    self.assertFalse(migration_frontend_ready())
                    response.geturl.return_value = "https://example.invalid"
                    self.assertFalse(migration_frontend_ready())
