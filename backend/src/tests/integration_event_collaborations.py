"""Independent organizer collaboration: disposable PostgreSQL only."""
import os
import secrets
import unittest
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import patch

if not os.getenv("DATABASE_URL", "").endswith("/tickettreat_ci"):
    raise RuntimeError("Disposable CI database required")

from fastapi.testclient import TestClient
from db.session import SessionLocal
from integration_pilot_ops import account_with_session
from integration_organizer_rewards import enroll_mfa
from demo_roles import EventOwnership
from demo_organizer_profiles import OrganizerPublicProfile
from demo_event_collaborations import EventCollaboration
from demo_email import EmailOutbox, render_email
import main


class EventCollaborationIntegration(unittest.TestCase):
    def test_scoped_invite_public_visibility_denial_and_revocation(self):
        suffix = secrets.token_hex(5)
        with SessionLocal() as db:
            owner, _, owner_password, owner_headers = account_with_session(db, "organizer")
            partner, _, partner_password, partner_headers = account_with_session(db, "organizer")
            outsider, _, outsider_password, outsider_headers = account_with_session(db, "organizer")
            event = main.Event(title="Joint workshop " + suffix, price=Decimal("0"),
                starts_at=(datetime.now(timezone.utc) + timedelta(days=3)).replace(tzinfo=None),
                max_participants=16, currency="CZK", location="Praha")
            db.add(event)
            db.flush()
            db.add(EventOwnership(event_id=event.id, owner_account_id=owner.id))
            for account, name in ((owner, "Owner"), (partner, "Partner")):
                db.add(OrganizerPublicProfile(
                    account_id=account.id, slug=f"{name.lower()}-{suffix}",
                    display_name=f"{name} Workshops", bio="An independent verified organizer",
                    published=True))
            db.commit()
            event_id, partner_id = event.id, partner.id
            owner_slug, partner_slug = f"owner-{suffix}", f"partner-{suffix}"

        with TestClient(main.app) as client:
            enroll_mfa(client, owner_headers, owner_password)
            enroll_mfa(client, partner_headers, partner_password)
            enroll_mfa(client, outsider_headers, outsider_password)
            public = client.get(f"/events/{event_id}")
            self.assertEqual(public.status_code, 200, public.text)
            self.assertEqual([o["slug"] for o in public.json()["organizer_profiles"]], [owner_slug])

            not_owner = client.post(f"/demo/manage/events/{event_id}/collaborations",
                headers=outsider_headers, json={"organizer_slug": partner_slug})
            self.assertEqual(not_owner.status_code, 403, not_owner.text)
            self.assertEqual(client.post(f"/demo/manage/events/{event_id}/collaborations",
                headers=owner_headers, json={"organizer_slug": owner_slug}).status_code, 422)
            with patch("demo_email.configured", return_value=True):
                invited = client.post(f"/demo/manage/events/{event_id}/collaborations",
                    headers=owner_headers, json={"organizer_slug": partner_slug})
            self.assertEqual(invited.status_code, 201, invited.text)
            self.assertEqual(invited.json()["status"], "invited")
            self.assertEqual(client.post(f"/demo/manage/collaborations/{event_id}/accept",
                headers=outsider_headers).status_code, 404)
            self.assertEqual(client.get(f"/demo/public/organizers/{partner_slug}").json()["upcoming_events"], [])
            self.assertEqual(len(client.get("/demo/manage/collaborations", headers=partner_headers).json()["incoming"]), 1)

            with SessionLocal() as db, patch.dict(os.environ, {"EMAIL_FROM": "TicketTreat <support@tickettreat.eu>"}):
                mail = db.query(EmailOutbox).filter(
                    EmailOutbox.kind == "event_collab_invite").order_by(EmailOutbox.id.desc()).first()
                self.assertIsNotNone(mail)
                rendered = render_email(mail, db)
                self.assertIn("/admin/collaborations", rendered["text"])
                self.assertNotIn("Bearer", rendered["text"])

            self.assertEqual(client.post(f"/demo/manage/collaborations/{event_id}/accept",
                headers=partner_headers).status_code, 200)
            public = client.get(f"/events/{event_id}").json()
            self.assertEqual([o["slug"] for o in public["organizer_profiles"]],
                             [owner_slug, partner_slug])
            partner_page = client.get(f"/demo/public/organizers/{partner_slug}").json()
            self.assertIn(event_id, [event["id"] for event in partner_page["upcoming_events"]])
            # A partner is not an event owner or member of the owner's team.
            self.assertEqual(client.get(f"/demo/manage/events/{event_id}",
                headers=partner_headers).status_code, 403)
            self.assertEqual(client.get(f"/demo/manage/events/{event_id}/participants",
                headers=partner_headers).status_code, 403)
            self.assertEqual(client.get(f"/demo/manage/events/{event_id}/paid-reservations",
                headers=partner_headers).status_code, 403)
            self.assertEqual(client.delete(f"/demo/manage/events/{event_id}/collaborations/{partner_id}",
                headers=outsider_headers).status_code, 403)
            self.assertEqual(client.delete(f"/demo/manage/events/{event_id}/collaborations/{partner_id}",
                headers=partner_headers).status_code, 200)
            self.assertEqual([o["slug"] for o in client.get(f"/events/{event_id}").json()["organizer_profiles"]],
                             [owner_slug])
            with SessionLocal() as db:
                self.assertEqual(db.get(EventCollaboration, (event_id, partner_id)).status, "revoked")


if __name__ == "__main__":
    unittest.main()
