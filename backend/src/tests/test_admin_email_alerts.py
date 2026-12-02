"""Operational admin emails: role-gated, durable, and never actual Resend calls."""
import os
import unittest
from datetime import datetime, timezone
from unittest.mock import patch

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from demo_account_bans import AccountBanAction, PermanentAccountBan
from demo_account_recovery import VerifiedEmail
from demo_accounts import WebAccount
from demo_admin_email_alerts import verified_admin_emails
from demo_admin_telegram_alerts import enqueue_admin_alert
from demo_email import EmailOutbox, render_email
from demo_roles import (GlobalAdminBinding, GlobalAdminDelegation,
                        OrganizerApplication, WebAccountRole)
from demo_support import SupportMessage, SupportTicket
from demo_privacy import PrivacyRequest


class AdminEmailAlertTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
        for model in (WebAccount, VerifiedEmail, WebAccountRole, GlobalAdminBinding,
                      GlobalAdminDelegation, OrganizerApplication, SupportTicket,
                      SupportMessage, AccountBanAction, PermanentAccountBan, PrivacyRequest, EmailOutbox):
            model.__table__.create(self.engine)
        self.db = sessionmaker(bind=self.engine)()
        for identifier in range(1, 6):
            self.db.add(WebAccount(id=identifier, email=f"user{identifier}@example.invalid",
                                   first_name="Private", last_name="Tester",
                                   password_hash="test", guest_id=identifier))
        for identifier in (1, 2, 3, 4):
            self.db.add(VerifiedEmail(account_id=identifier, verified_at=datetime.now(timezone.utc)))
        self.db.add(GlobalAdminDelegation(account_id=3, email="user3@example.invalid", granted_by=2))
        self.db.add(OrganizerApplication(account_id=1, status="pending"))
        self.db.add(SupportTicket(id=77, account_id=1, category="technical",
                                  subject="Sensitive name <script>", status="open"))
        self.db.add(SupportMessage(id=88, ticket_id=77, author_account_id=1,
                                   author_role="customer", body="Secret support message"))
        self.db.flush()
        self.env = patch.dict(os.environ, {"GLOBAL_ADMIN_ACCOUNT_IDS": "2,5",
                                        "GLOBAL_ADMIN_EMAILS": "",
                                        "EMAIL_NOTIFICATIONS_ENABLED": "true",
                                        "EMAIL_FROM": "TicketTreat <alerts@tickettreat.eu>",
                                        "RESEND_API_KEY": "test-only-do-not-send",
                                        "WEB_APP_URL": "https://tickettreat.eu"})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.db.close()
        self.engine.dispose()

    def queue(self, kind, notification_id, occurrence=""):
        with patch("demo_telegram_notifications.configured", return_value=False):
            return enqueue_admin_alert(self.db, kind=kind, object_id=notification_id,
                                       notification_id=notification_id, occurrence=occurrence)

    def test_verified_global_admins_get_mail_even_without_telegram(self):
        self.assertEqual(set(verified_admin_emails(self.db)),
                         {(2, "user2@example.invalid"), (3, "user3@example.invalid")})
        self.assertEqual(self.queue("admin_organizer", 1, "12345"), 2)
        self.db.flush()
        rows = self.db.query(EmailOutbox).all()
        self.assertEqual(len(rows), 2)
        self.assertEqual({row.recipient for row in rows},
                         {"user2@example.invalid", "user3@example.invalid"})
        self.assertEqual({row.event_key for row in rows},
                         {"admin-email:admin_organizer:1:12345:2",
                          "admin-email:admin_organizer:1:12345:3"})
        self.assertTrue(all(row.notice_id is None for row in rows))
        self.assertTrue(all(row.state == "pending" for row in rows))
        payload = render_email(rows[0], self.db)
        self.assertEqual(payload["to"], [rows[0].recipient])
        self.assertIn("organizer", payload["subject"].lower())
        self.assertIn("https://tickettreat.eu/admin/organizers", payload["html"])
        self.assertNotIn("Private Tester", payload["html"])

    def test_idempotent_requeue_and_new_occurrence(self):
        self.queue("admin_organizer", 1, "12345")
        self.db.flush()
        self.queue("admin_organizer", 1, "12345")
        self.db.flush()
        self.assertEqual(self.db.query(EmailOutbox).count(), 2)
        self.queue("admin_organizer", 1, "67890")
        self.db.flush()
        self.assertEqual(self.db.query(EmailOutbox).count(), 4)

    def test_support_mail_has_no_customer_subject_body_or_email(self):
        self.queue("admin_support_new", 88)
        self.db.flush()
        payload = render_email(self.db.query(EmailOutbox).first(), self.db)
        self.assertIn("/admin/support?ticket=77", payload["html"])
        for sensitive in ("Sensitive name", "Secret support message", "user1@example.invalid"):
            self.assertNotIn(sensitive, payload["html"])
            self.assertNotIn(sensitive, payload["text"])

    def test_revoke_admin_or_resolve_application_before_delivery(self):
        self.queue("admin_organizer", 1, "12345")
        self.db.flush()
        delegated = self.db.query(EmailOutbox).filter_by(recipient="user3@example.invalid").one()
        self.db.get(GlobalAdminDelegation, 3).revoked_at = datetime.now(timezone.utc)
        self.db.flush()
        self.assertIsNone(render_email(delegated, self.db))
        self.db.get(OrganizerApplication, 1).status = "approved"
        self.db.flush()
        permanent = self.db.query(EmailOutbox).filter_by(recipient="user2@example.invalid").one()
        self.assertIsNone(render_email(permanent, self.db))

    def test_privacy_reminders_are_generic_deduplicated_and_stop_after_resolution(self):
        now=datetime.now(timezone.utc)
        self.db.add(PrivacyRequest(id=99,account_id=1,status="pending",created_at=now,updated_at=now))
        self.db.flush()
        self.queue("admin_privacy",99,"received")
        self.db.flush()
        self.queue("admin_privacy",99,"received")
        self.db.flush()
        self.assertEqual(self.db.query(EmailOutbox).count(),2)
        self.queue("admin_privacy",99,"day3")
        self.db.flush()
        self.assertEqual(self.db.query(EmailOutbox).count(),4)
        for row in self.db.query(EmailOutbox).all():
            payload=render_email(row,self.db)
            self.assertIsNotNone(payload)
            self.assertNotIn("user1@example.invalid",payload["text"]+payload["html"])
            self.assertNotIn("Private Tester",payload["html"])
        self.db.get(PrivacyRequest,99).status="fulfilled"
        self.db.flush()
        self.assertTrue(all(render_email(row,self.db) is None for row in self.db.query(EmailOutbox).all()))

    def test_privacy_never_enqueues_telegram_even_if_configured(self):
        with patch("demo_telegram_notifications.configured", return_value=True), \
             patch("demo_admin_telegram_alerts.linked_global_admins") as recipients, \
             patch("demo_telegram_notifications._insert_rows") as insert:
            self.assertEqual(enqueue_admin_alert(self.db, kind="admin_privacy",
                object_id=99, notification_id=99, occurrence="received"), 2)
            recipients.assert_not_called()
            insert.assert_not_called()

    def test_security_denials_remain_telegram_only(self):
        self.assertEqual(self.queue("admin_security", 999), 0)
        self.db.flush()
        self.assertEqual(self.db.query(EmailOutbox).count(), 0)


if __name__ == "__main__":
    unittest.main()
