"""The fake seller must never overwrite identities or silently assert KYC."""
import os
import unittest
from unittest.mock import Mock, patch

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from db.base import Base
from db.models import Event
from demo_accounts import WebAccount
from demo_finance import OrganizerFinanceProfile, OrganizerFinanceAudit, StripeAccountProvision
from demo_qa_access import QA_ENVIRONMENT_ID, QA_PROJECT_ID
from demo_qa_organizer import DEMO_EMAIL, DEMO_EVENT_TITLE, DEMO_ICO, DEMO_NAME, seed_qa_organizer
from demo_roles import EventOwnership, GlobalAdminDelegation, WebAccountRole
from demo_publication import EventPublication


TEST_ENV = {
    "QA_RELAXED_AUTH": "true", "QA_DEMO_ORGANIZER_SEED": "true",
    "APP_ENV": "staging", "RAILWAY_PROJECT_ID": QA_PROJECT_ID,
    "RAILWAY_ENVIRONMENT_ID": QA_ENVIRONMENT_ID,
    "RAILWAY_ENVIRONMENT_NAME": "qa", "STRIPE_CHECKOUT_MODE": "test",
    "STRIPE_SANDBOX_ENABLED": "true", "STRIPE_LIVE_CHECKOUT_APPROVED": "NO",
    "GLOBAL_ADMIN_ACCOUNT_IDS": "1",
    "QA_DEMO_ORGANIZER_PASSWORD": "OnlyForTest_ThisIsNotProd_1357",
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
            conn.exec_driver_sql("CREATE TABLE demo_guests ("
                "id INTEGER PRIMARY KEY AUTOINCREMENT, access_token VARCHAR(64) NOT NULL, "
                "first_name VARCHAR(100) NOT NULL, last_name VARCHAR(100), email VARCHAR(255))")
            conn.exec_driver_sql("CREATE TABLE event_language_settings ("
                "id INTEGER PRIMARY KEY AUTOINCREMENT, event_id INTEGER NOT NULL, "
                "language VARCHAR(2) NOT NULL, "
                "UNIQUE(event_id, language))")
        Base.metadata.create_all(self.engine, tables=[
            WebAccount.__table__, OrganizerFinanceProfile.__table__,
            StripeAccountProvision.__table__, WebAccountRole.__table__,
            GlobalAdminDelegation.__table__, Event.__table__,
            EventOwnership.__table__, EventPublication.__table__])
        self.factory = sessionmaker(bind=self.engine)
        with self.factory.begin() as db:
            from sqlalchemy import text
            db.execute(text("INSERT INTO demo_guests "
                "(id, access_token, first_name, last_name, email) "
                "VALUES (1, 'admin_guest_token', 'QA', 'Owner', 'qa.owner@example.test')"))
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
            owner = db.query(WebAccount).filter(WebAccount.email == DEMO_EMAIL).one()
            self.assertEqual(db.get(WebAccountRole, owner.id).role, "organizer")
            self.assertIsNone(db.get(OrganizerFinanceProfile, 1))
            profile = db.get(OrganizerFinanceProfile, owner.id)
            self.assertEqual(profile.legal_name, DEMO_NAME)
            self.assertEqual(profile.ico, DEMO_ICO)
            self.assertEqual(profile.vat_status, "non_payer")
            self.assertEqual(profile.stripe_account_id, "acct_1QAOnlyDemo012345")
            self.assertIsNone(profile.verified_at)
            self.assertFalse(profile.charges_enabled)
            self.assertFalse(profile.payouts_enabled)
            self.assertEqual(db.query(OrganizerFinanceAudit).count(), 2)
            event = db.query(Event).filter(Event.title == DEMO_EVENT_TITLE).one()
            self.assertEqual(str(event.price), "20.00")
            self.assertEqual(db.get(EventOwnership, event.id).owner_account_id, owner.id)
            self.assertEqual(db.get(EventPublication, event.id).status, "published")
            self.assertEqual(db.query(Event).count(), 1)

    def test_legacy_ten_czk_fixture_is_upgraded_without_touching_seller_profile(self):
        with patch.dict(os.environ, TEST_ENV):
            self.assertEqual(seed_qa_organizer(self.factory,
                Mock(return_value="acct_1QAOnlyDemo012345")), "connected")
            with self.factory.begin() as db:
                owner = db.query(WebAccount).filter(WebAccount.email == DEMO_EMAIL).one()
                event = db.query(Event).join(
                    EventOwnership, EventOwnership.event_id == Event.id).filter(
                    EventOwnership.owner_account_id == owner.id).one()
                event.title = "QA Stripe checkout - 10 CZK (TEST ONLY)"
                event.price = 10
                db.get(OrganizerFinanceProfile, owner.id).legal_name = "User-modified QA legal identity"
            self.assertEqual(seed_qa_organizer(self.factory), "existing_profile_preserved")
        with self.factory() as db:
            event = db.query(Event).one()
            self.assertEqual(event.title, DEMO_EVENT_TITLE)
            self.assertEqual(str(event.price), "20.00")
            owner = db.query(WebAccount).filter(WebAccount.email == DEMO_EMAIL).one()
            self.assertEqual(db.get(OrganizerFinanceProfile, owner.id).legal_name,
                             "User-modified QA legal identity")
            self.assertEqual(db.query(Event).count(), 1)

    def test_production_guard_fails_closed(self):
        merchant = Mock()
        with patch.dict(os.environ, {**TEST_ENV, "APP_ENV": "production"}):
            self.assertEqual(seed_qa_organizer(self.factory, merchant), "disabled")
        merchant.assert_not_called()
        with self.factory() as db:
            self.assertIsNone(db.get(OrganizerFinanceProfile, 1))

    def test_preserves_admin_identity_and_creates_separate_organizer(self):
        with self.factory.begin() as db:
            db.add(OrganizerFinanceProfile(owner_account_id=1,
                legal_name="Existing Seller Ltd", ico="12345679", vat_status="payer"))
        merchant = Mock()
        with patch.dict(os.environ, TEST_ENV):
            self.assertEqual(seed_qa_organizer(self.factory,
                Mock(return_value="acct_1QAOnlyDemo012345")), "connected")
        with self.factory() as db:
            self.assertEqual(db.get(OrganizerFinanceProfile, 1).legal_name,
                             "Existing Seller Ltd")
            self.assertIsNone(db.get(StripeAccountProvision, 1))
            owner = db.query(WebAccount).filter(WebAccount.email == DEMO_EMAIL).one()
            self.assertEqual(db.get(OrganizerFinanceProfile, owner.id).ico, DEMO_ICO)

    def test_retry_after_stripe_error_uses_persisted_intent(self):
        from demo_stripe_sandbox import StripeSandboxError
        with patch.dict(os.environ, TEST_ENV):
            self.assertEqual(seed_qa_organizer(self.factory,
                Mock(side_effect=StripeSandboxError("unavailable"))), "stripe_pending")
            self.assertEqual(seed_qa_organizer(self.factory,
                Mock(return_value="acct_1QAOnlyDemo012345")), "connected")
        with self.factory() as db:
            self.assertEqual(db.query(OrganizerFinanceAudit).count(), 2)
            owner = db.query(WebAccount).filter(WebAccount.email == DEMO_EMAIL).one()
            self.assertEqual(db.get(StripeAccountProvision, owner.id).account_id,
                             "acct_1QAOnlyDemo012345")


if __name__ == "__main__":
    unittest.main()
