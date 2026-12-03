"""Private financial approval flow. Disposable PostgreSQL CI ONLY."""
import os
import secrets
import unittest
from datetime import datetime, timedelta, timezone
from decimal import Decimal

if not os.getenv("DATABASE_URL", "").endswith("/tickettreat_ci"):
    raise RuntimeError("Disposable CI database required")

from fastapi.testclient import TestClient
from db.session import SessionLocal
from integration_pilot_ops import account_with_session
from integration_organizer_rewards import enroll_mfa
from demo_roles import EventOwnership
from demo_organizer_profiles import OrganizerPublicProfile
from demo_collaboration_finance import EventSplitVersion, EventSplitAudit
import main


class FinanceSandboxIntegration(unittest.TestCase):
    def test_dual_approval_revisions_membership_and_privacy(self):
        suffix = secrets.token_hex(5)
        with SessionLocal() as db:
            owner, _, owner_password, owner_headers = account_with_session(db, "organizer")
            partner, _, partner_password, partner_headers = account_with_session(db, "organizer")
            outsider, _, outsider_password, outsider_headers = account_with_session(db, "organizer")
            event = main.Event(title="Joint finance sandbox " + suffix, price=Decimal("0"),
                starts_at=(datetime.now(timezone.utc) + timedelta(days=3)).replace(tzinfo=None),
                max_participants=16, currency="CZK", location="Praha")
            db.add(event)
            db.flush()
            db.add(EventOwnership(event_id=event.id, owner_account_id=owner.id))
            for account, name in ((owner, "Finance Owner"), (partner, "Finance Partner")):
                db.add(OrganizerPublicProfile(account_id=account.id, slug=f"{name.lower().replace(' ', '-')}-{suffix}",
                    display_name=name, bio="Financial test organizer", published=True))
            db.commit()
            event_id, owner_id, partner_id = event.id, owner.id, partner.id
            partner_slug = f"finance-partner-{suffix}"

        base = f"/demo/manage/events/{event_id}/collaboration-split"
        with TestClient(main.app) as client:
            enroll_mfa(client, owner_headers, owner_password)
            enroll_mfa(client, partner_headers, partner_password)
            enroll_mfa(client, outsider_headers, outsider_password)
            # No split exists without an accepted collaboration.
            self.assertEqual(client.get(base, headers=owner_headers).status_code, 409)
            invite = client.post(f"/demo/manage/events/{event_id}/collaborations",
                headers=owner_headers, json={"organizer_slug": partner_slug})
            self.assertEqual(invite.status_code, 201, invite.text)
            self.assertEqual(client.post(f"/demo/manage/collaborations/{event_id}/accept",
                headers=partner_headers).status_code, 200)
            self.assertEqual(client.get(base, headers=outsider_headers).status_code, 403)
            self.assertEqual(client.post(base + "/default", headers=outsider_headers).status_code, 403)

            default = client.get(base, headers=partner_headers)
            self.assertEqual(default.status_code, 200, default.text)
            self.assertEqual([x["basis_points"] for x in default.json()["default_shares"]], [5000, 5000])
            submitted = client.post(base + "/default", headers=partner_headers)
            self.assertEqual(submitted.status_code, 201, submitted.text)
            self.assertEqual(submitted.json()["status"], "pending")
            self.assertEqual(client.post(base + "/preview", headers=owner_headers,
                json={"amount_minor":101}).status_code, 409)
            self.assertEqual(client.post(base + "/default", headers=owner_headers).status_code, 409)
            first_id = submitted.json()["id"]
            self.assertEqual(client.post(base + "/approve", headers=owner_headers, json={"proposal_id": first_id, "confirm": False}).status_code,422)
            one = client.post(base + "/approve", headers=owner_headers, json={"proposal_id":first_id,"confirm":True})
            self.assertEqual(one.status_code, 200, one.text)
            self.assertEqual(one.json()["status"], "pending")
            approved = client.post(base + "/approve", headers=partner_headers, json={"proposal_id":first_id,"confirm":True})
            self.assertEqual(approved.status_code, 200, approved.text)
            self.assertEqual(approved.json()["status"], "approved")
            quote = client.post(base + "/preview", headers=owner_headers,
                json={"amount_minor": 101})
            self.assertEqual(quote.status_code, 200, quote.text)
            self.assertEqual(quote.json()["test_only"], True)
            self.assertEqual(quote.json()["payment_enabled"], False)
            self.assertEqual(sorted(x["amount_minor"] for x in quote.json()["allocations"]), [50, 51])

            revision = client.post(base, headers=partner_headers, json={"shares": [
                {"organization_account_id": owner_id, "basis_points": 7000},
                {"organization_account_id": partner_id, "basis_points": 3000}]})
            self.assertEqual(revision.status_code, 201, revision.text)
            self.assertEqual(revision.json()["version"], 2)
            self.assertTrue(all(not v["approved"] for v in revision.json()["shares"]))
            self.assertEqual(client.post(base + "/preview", headers=partner_headers,
                json={"amount_minor":1000}).status_code, 409)
            self.assertEqual(client.post(base, headers=owner_headers, json={"shares": [
                {"organization_account_id": owner_id, "basis_points": 7000},
                {"organization_account_id": partner_id, "basis_points": 3100}]}).status_code, 422)
            revision_id = revision.json()["id"]
            self.assertEqual(client.post(base + "/approve", headers=owner_headers, json={"proposal_id":first_id,"confirm":True}).status_code,409)
            self.assertEqual(client.post(base + "/approve", headers=owner_headers, json={"proposal_id":revision_id,"confirm":True}).status_code, 200)
            self.assertEqual(client.post(base + "/reject", headers=partner_headers, json={"proposal_id":revision_id,"confirm":True}).json()["status"], "rejected")
            self.assertEqual(client.post(base + "/approve", headers=owner_headers, json={"proposal_id":revision_id,"confirm":True}).status_code, 409)

            third = client.post(base, headers=owner_headers, json={"shares": [
                {"organization_account_id": owner_id, "basis_points": 7000},
                {"organization_account_id": partner_id, "basis_points": 3000}]})
            self.assertEqual(third.status_code, 201, third.text)
            third_id = third.json()["id"]
            self.assertEqual(client.post(base + "/approve", headers=owner_headers,json={"proposal_id":third_id,"confirm":True}).status_code,200)
            self.assertEqual(client.post(base + "/approve", headers=partner_headers,json={"proposal_id":third_id,"confirm":True}).json()["status"],"approved")

            model_a = {"gross_minor":1000,"refund_minor":100,"fee_minor":50,
                       "expense_minor":200,"reserve_minor":100}
            result = client.post(base + "/model-a-preview",headers=owner_headers,json=model_a)
            self.assertEqual(result.status_code,200,result.text)
            self.assertFalse(result.json()["inputs_verified"])
            self.assertFalse(result.json()["payment_enabled"])
            self.assertEqual(result.json()["distributable_minor"],550)
            self.assertEqual(client.post(base + "/model-a-preview",headers=outsider_headers,json=model_a).status_code,403)

            # Leaving invalidates a prior financial agreement, even if later re-invited.
            self.assertEqual(client.delete(
                f"/demo/manage/events/{event_id}/collaborations/{partner_id}",
                headers=partner_headers).status_code, 200)
            self.assertEqual(client.post(base + "/preview", headers=owner_headers,
                json={"amount_minor":1000}).status_code, 409)
            with SessionLocal() as db:
                self.assertEqual(db.query(EventSplitVersion).filter(
                    EventSplitVersion.event_id == event_id).count(), 3)
                self.assertGreater(db.query(EventSplitAudit).filter(
                    EventSplitAudit.event_id == event_id).count(), 5)


if __name__ == "__main__":
    unittest.main()
