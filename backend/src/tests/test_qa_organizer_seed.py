"""The fake seller must never overwrite identities or silently assert KYC."""
import os
import unittest
from unittest.mock import Mock, patch

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from db.base import Base
from demo_accounts import WebAccount
from demo_finance import OrganizerFinanceProfile, OrganizerFinanceAudit, StripeAccountProvision
from demo_qa_access import QA_ENVIRONMENT_ID, QA_PROJECT_ID
from demo_qa_organizer import DEMO_ICO, DEMO_NAME, seed_qa_organizer


TEST_ENV = {
    "QA_RELAXED_AUTH": "true", "QA_DEMO_ORGANIZER_SEED": "true",
    "APP_ENV": "staging", "RAILWAY_PROJECT_ID": QA_PROJECT_ID,
    "RAILWAY_ENVIRONMENT_ID": QA_ENVIRONMENT_ID,
    "RAILWAY_ENVIRONMENT_NAME": "qa", "STRIPE_CHECKOUT_MODE": "test",
    "STRIPE_SANDBOX_ENABLED": "true", "STRIPE_LIVE_CHECKOUT_APPROVED": "NO",
    "GLOBAL_ADMIN_ACCOUNT_IDS": "1",
}


class TestQAOrganizerSeed(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite+pysqlite:///:memory:",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool)
        # SQLite does not auto-increment BIGINT primary keys; mirror the
        # production audit's integer identity for these local-only tests.
        with self.engine.begin() as conn:
            conn.exec_driver_sql("CREATE TABLE tt_finance_profile_audit ("
                "id INTEGER PRIMARY KEY AUTOINCREMENT, owner_account_id INTEGER NOT NULL, "
                "actor_account_id INTEGER NOT NULL, action VARCHAR(30) NOT NULL, "
                "created_at DATETIME NOT NULL)")
        Base.metadata.create_all(self.engine, tables=[
            WebAccount.__table__, OrganizerFinanceProfile.__table__,
            StripeAccountProvision.__table__])
        self.factory = sessionmaker(bind=self.engine)
        with self.factory.begin() as db:
            db.add(WebAccount(id=1, email="qa.owner@example.test",
                password_hash="unused", first_name="QA", last_name="Owner",
                guest_id=1, contact_preference="email"))

    def tearDown(self):
        self.engine.dispose()

    def test_creates_synthetic_profile_and_links_sandbox_once(self):
        merchant = Mock(return_value="acct_1QAOnlyDemo012345")
        with patch.dict(os.environ, TEST_ENV):
            self.assertEqual(seed_qa_organizer(self.factory, merchant), "connected")
            self.assertEqual(seed_qa_organizer(self.factory, merchant), "already_connected")
        merchant.assert_called_once()
        with self.factory() as db:
            profile = db.get(OrganizerFinanceProfile, 1)
            self.assertEqual(profile.legal_name, DEMO_NAME)
            self.assertEqual(profile.ico, DEMO_ICO)
            self.assertEqual(profile.vat_status, "non_payer")
            self.assertEqual(profile.stripe_account_id, "acct_1QAOnlyDemo012345")
            self.assertIsNone(profile.verified_at)
            self.assertFalse(profile.charges_enabled)
            self.assertFalse(profile.payouts_enabled)
            self.assertEqual(db.query(OrganizerFinanceAudit).count(), 2)

    def test_production_guard_fails_closed(self):
        merchant = Mock()
        with patch.dict(os.environ, {**TEST_ENV, "APP_ENV": "production"}):
            self.assertEqual(seed_qa_organizer(self.factory, merchant), "disabled")
        merchant.assert_not_called()
        with self.factory() as db:
            self.assertIsNone(db.get(OrganizerFinanceProfile, 1))

    def test_preserves_existing_organization_identity(self):
        with self.factory.begin() as db:
            db.add(OrganizerFinanceProfile(owner_account_id=1,
                legal_name="Existing Seller Ltd", ico="12345679", vat_status="payer"))
        merchant = Mock()
        with patch.dict(os.environ, TEST_ENV):
            self.assertEqual(seed_qa_organizer(self.factory, merchant), "existing_profile_preserved")
        merchant.assert_not_called()
        with self.factory() as db:
            self.assertEqual(db.get(OrganizerFinanceProfile, 1).legal_name,
                             "Existing Seller Ltd")
            self.assertIsNone(db.get(StripeAccountProvision, 1))

    def test_retry_after_stripe_error_uses_persisted_intent(self):
        from demo_stripe_sandbox import StripeSandboxError
        with patch.dict(os.environ, TEST_ENV):
            self.assertEqual(seed_qa_organizer(self.factory,
                Mock(side_effect=StripeSandboxError("unavailable"))), "stripe_pending")
            self.assertEqual(seed_qa_organizer(self.factory,
                Mock(return_value="acct_1QAOnlyDemo012345")), "connected")
        with self.factory() as db:
            self.assertEqual(db.query(OrganizerFinanceAudit).count(), 2)
            self.assertEqual(db.get(StripeAccountProvision, 1).account_id,
                             "acct_1QAOnlyDemo012345")


if __name__ == "__main__":
    unittest.main()
