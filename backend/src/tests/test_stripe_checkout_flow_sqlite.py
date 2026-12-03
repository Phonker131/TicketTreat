"""Offline full HTTP checkout/webhook/refund flow on an isolated SQLite DB.

This exercises ownership, SQL state transitions and exact-once issuance, but
SQLite cannot prove PostgreSQL event-row concurrency. Run staging PG tests too.
"""
from __future__ import annotations

import os
import secrets
import unittest
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch

# Main registers FastAPI routes at import but this test never opens its engine.
# Explicitly route any default DSN to a non-listening local port.
os.environ.setdefault("DATABASE_URL", "postgresql://invalid@127.0.0.1:1/tickettreat_ci")

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import BigInteger, create_engine, func
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool


@compiles(BigInteger, "sqlite")
def _sqlite_bigint_as_integer(element, compiler, **kw):
    # SQLite autoincrements only a column whose DDL type is literally INTEGER.
    return "INTEGER"

from db.base import Base
from db.models import Event
from demo_accounts import WebAccount
from demo_account_recovery import VerifiedEmail
from demo_email import EmailOutbox
from demo_event_access import EventAccess
from demo_publication import EventPublication
from demo_pilot_ops import EventPilotSettings
from demo_waitlist_offers import WaitlistOffer
from demo_roles import EventOwnership
from demo_finance import (OrganizerFinanceProfile, OrganizerContractAcceptance,
                          OrganizerContractVersion, FinanceLedgerEntry,
                          FinanceDocument, FinanceDocumentPayload, contract_digest)
from demo_econtracts import ContractEvidence, ContractSigningApproval, DECLARATION, canonical, digest, seal_for
from demo_stripe_api import install_stripe_api
from demo_stripe_payments import StripeCheckoutAttempt, StripeWebhookReceipt, StripeSellerSecurityEvent, active_hold_count
from demo_stripe_sandbox import StripeSandboxError
# The actual app initializes PostgreSQL tables at import time. This offline
# test only uses the model classes; suppress that one global DDL call.
with patch.dict(os.environ, {"APP_ENV": "test"}), patch("sqlalchemy.schema.MetaData.create_all"):
    import main

CONNECTED = "acct_sellerTest0123456789"
SESSION = "cs_test_" + "s" * 30
PI = "pi_payment0123456789"


class StripeCheckoutFlowSQLite(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite:///:memory:",
                                    connect_args={"check_same_thread": False},
                                    poolclass=StaticPool)
        Base.metadata.create_all(self.engine, tables=[
            Event.__table__, main.DemoGuest.__table__, main.DemoTicket.__table__,
            WebAccount.__table__, VerifiedEmail.__table__, EmailOutbox.__table__, EventOwnership.__table__, EventAccess.__table__,
            EventPublication.__table__, EventPilotSettings.__table__,
            WaitlistOffer.__table__,
            OrganizerFinanceProfile.__table__, OrganizerContractVersion.__table__,
            OrganizerContractAcceptance.__table__, ContractSigningApproval.__table__, ContractEvidence.__table__, FinanceLedgerEntry.__table__,
            FinanceDocument.__table__, FinanceDocumentPayload.__table__,
            StripeCheckoutAttempt.__table__, StripeWebhookReceipt.__table__, StripeSellerSecurityEvent.__table__,
        ])
        self.sessions = sessionmaker(bind=self.engine)
        self.guest_id = 2
        self.owner_id = 7
        self.evidence_keys = patch.dict(os.environ, {"TT_ECONTRACT_EVIDENCE_KEYS_JSON":'{"ci":"'+"a"*64+'"}'})
        self.evidence_keys.start()
        self.addCleanup(self.evidence_keys.stop)
        with self.sessions.begin() as db:
            db.add(main.DemoGuest(id=self.guest_id, access_token=secrets.token_urlsafe(32),
                                  first_name="Buyer", email="buyer@example.invalid"))
            db.add(WebAccount(id=self.owner_id, password_hash="not-a-real-secret",
                              first_name="Seller", last_name="Test", email="seller@example.invalid", guest_id=999))
            db.add(Event(id=41, title="Test Concert", price=Decimal("129.90"),
                         currency="CZK", max_participants=1,
                         starts_at=datetime.utcnow()+timedelta(hours=3), is_cancelled=False))
            db.add(EventOwnership(event_id=41, owner_account_id=self.owner_id))
            db.add(OrganizerFinanceProfile(owner_account_id=self.owner_id,
                        legal_name="Concert Seller s.r.o.", ico="00177041",
                        vat_status="non_payer",
                        stripe_account_id=CONNECTED, charges_enabled=True,
                        payouts_enabled=True, verified_at=datetime.now(timezone.utc)))
            db.add(OrganizerContractVersion(id=1, version="ci-test", language="cs",
                    body="Test agreement", sha256=contract_digest("Test agreement"), status="published",
                    published_at=datetime.now(timezone.utc)))
            db.add(OrganizerContractAcceptance(id=1, owner_account_id=self.owner_id,
                    signer_account_id=self.owner_id, contract_id=1,
                    contract_sha256=contract_digest("Test agreement"), accepted_at=datetime.now(timezone.utc)))
            db.add(OrganizerContractVersion(id=2, version="ci-test", language="en",
                    body="English test agreement", sha256=contract_digest("English test agreement"), status="published",
                    published_at=datetime.now(timezone.utc)-timedelta(seconds=1)))
            db.add(WebAccount(id=8, password_hash="not-a-real-secret", first_name="Reviewer",
                              last_name="Test", guest_id=998))
            identity = {"seller_name":"Concert Seller s.r.o.","seller_ico":"00177041",
                        "seller_address":"Test address","signer_name":"Seller Test",
                        "signer_email":"seller@example.invalid","authority_reference":"test authority",
                        "operator_name":"Test operator","operator_ico":"12345678",
                        "operator_address":"Test address","operator_offer_reference":"test offer",
                        "material_terms_cs":"Test CS terms","material_terms_en":"Test EN terms"}
            db.add(ContractSigningApproval(id=1, owner_account_id=self.owner_id, signer_account_id=self.owner_id,
                        reviewer_account_id=8, version="ci-test", cs_sha256=digest("Test agreement"),
                        en_sha256=digest("English test agreement"), identity_json=canonical(identity),
                        reviewed_at=datetime.now(timezone.utc)-timedelta(seconds=1)))
            payload=canonical({"acceptance_id":1,"approval_id":1,"owner_account_id":self.owner_id,
                               "signer_account_id":self.owner_id,"version":"ci-test",
                               "cs_sha256":digest("Test agreement"),"en_sha256":digest("English test agreement"),
                               "identity":identity,"method":"web_mfa_ack","language":"cs","declaration":DECLARATION["cs"],
                               "body_cs":"Test agreement","body_en":"English test agreement",
                               "confirmed_authority":True,"confirmed_terms":True})
            evidence=ContractEvidence(id=1, acceptance_id=1, owner_account_id=self.owner_id, approval_id=1,
                        version="ci-test", evidence_json=payload, evidence_sha256=digest(payload),
                        pdf_bytes=b"%PDF-fixture", pdf_sha256=digest(b"%PDF-fixture"),seal_key_id="ci")
            evidence.seal_hmac=seal_for(evidence)
            db.add(evidence)
        self.legal_switches = patch.dict(os.environ, {"TT_ECONTRACT_SIGNING_ENABLED":"YES",
            "TT_ECONTRACT_APPROVED_VERSION":"ci-test", "TT_ECONTRACT_CS_SHA256":digest("Test agreement"),
            "TT_ECONTRACT_EN_SHA256":digest("English test agreement")})
        self.legal_switches.start()
        self.fake_main = SimpleNamespace(
            Event=Event, DemoGuest=main.DemoGuest, DemoTicket=main.DemoTicket,
            event_has_started=main.event_has_started,
            normalize_event_datetime=main.normalize_event_datetime,
            price_decimal=main.price_decimal,
            telegram_guest_has_bot_registration=lambda db, guest, event_id: False,
            get_registered_count=lambda db, event_id: int(db.query(func.count(main.DemoTicket.id)).filter(
                main.DemoTicket.event_id == event_id,
                main.DemoTicket.ticket_status == "active").scalar() or 0)
                + active_hold_count(db,event_id),
        )

        def get_db():
            with self.sessions() as db:
                yield db

        def guest_for():
            return SimpleNamespace(id=self.guest_id,email="buyer@example.invalid")
        self.guest_dependency = guest_for

        self.app = FastAPI()
        install_stripe_api(self.app, get_db, self.fake_main, guest_for)
        self.client = TestClient(self.app)
        self.switches = patch.multiple("demo_stripe_api", mode=lambda: "test",
                  account_ready=lambda account: account == CONNECTED,
                  create_session=lambda *args, **kwargs: {
                      "id": SESSION, "client_secret": SESSION + "_secret_" + "a" * 30,
                      "connected_account": CONNECTED,
                      "publishable_key": "pk_test_" + "k" * 30})
        self.switches.start()

    def tearDown(self):
        self.switches.stop()
        self.legal_switches.stop()
        self.client.close()
        self.engine.dispose()

    def test_signed_bank_change_revokes_approval_without_duplicate_revocation(self):
        with self.sessions.begin() as db:
            db.get(OrganizerFinanceProfile,self.owner_id).verified_payout_sha256="a"*64
        event={"id":"evt_bank_change_123","type":"account.external_account.updated",
               "account":CONNECTED,"livemode":True,"data":{"object":{}}}
        with patch.dict(os.environ,{"STRIPE_PILOT_CONNECTED_ACCOUNT":CONNECTED,
                                    "STRIPE_PILOT_OWNER_ID":str(self.owner_id)}), \
             patch("demo_stripe_api.mode",return_value="live"), \
             patch("demo_stripe_api.signed_event",return_value=event):
            self.assertEqual(self.client.post("/demo/stripe/connect/webhook",data=b"signed").status_code,200)
            with self.sessions.begin() as db:
                row=db.get(OrganizerFinanceProfile,self.owner_id)
                self.assertIsNone(row.verified_at)
                self.assertIsNone(row.verified_payout_sha256)
                self.assertFalse(row.charges_enabled)
                self.assertFalse(row.payouts_enabled)
                self.assertEqual(db.query(StripeSellerSecurityEvent).count(),1)
                row.verified_at=datetime.now(timezone.utc)
                row.verified_payout_sha256="b"*64
            self.assertEqual(self.client.post("/demo/stripe/connect/webhook",data=b"signed").json().get("duplicate"),True)
            with self.sessions() as db:
                self.assertEqual(db.get(OrganizerFinanceProfile,self.owner_id).verified_payout_sha256,"b"*64)
            event["id"]="evt_other_bank_change"
            event["account"]="acct_foreign123456789"
            self.assertEqual(self.client.post("/demo/stripe/connect/webhook",data=b"signed").json().get("ignored"),True)

    def test_sandbox_security_hold_is_opt_in_scoped_and_sticky(self):
        signed={"id":"evt_qa_bank_change","type":"account.external_account.updated",
                "account":CONNECTED,"livemode":False,"data":{"object":{}}}
        env={"STRIPE_TEST_SECURITY_HOLD_ENABLED":"YES",
             "STRIPE_TEST_SECURITY_HOLD_EVENT_ID":"41"}
        with patch.dict(os.environ,env), patch("demo_stripe_api.signed_event",return_value=signed):
            # Outside the explicit QA boundary the test event is ignored.
            with patch("demo_qa_access.qa_relaxed_auth",return_value=False):
                self.assertTrue(self.client.post("/demo/stripe/connect/webhook",data=b"signed").json()["ignored"])
            with patch("demo_qa_access.qa_relaxed_auth",return_value=True):
                self.assertTrue(self.client.get("/demo/me/events/41/stripe-checkout").json()["available"])
                with patch.dict(os.environ,{"STRIPE_TEST_SECURITY_HOLD_EVENT_ID":"42"}):
                    self.assertTrue(self.client.post("/demo/stripe/connect/webhook",data=b"signed").json()["ignored"])
                signed["account"]="acct_foreign123456789"
                self.assertTrue(self.client.post("/demo/stripe/connect/webhook",data=b"signed").json()["ignored"])
                signed["account"]=CONNECTED
                result=self.client.post("/demo/stripe/connect/webhook",data=b"signed")
                self.assertEqual(result.status_code,200,result.text)
                self.assertTrue(result.json()["seller_review_required"])
                self.assertTrue(self.client.post("/demo/stripe/connect/webhook",data=b"signed").json()["duplicate"])
                with self.sessions.begin() as db:
                    row=db.get(OrganizerFinanceProfile,self.owner_id)
                    self.assertIsNone(row.verified_at)
                    self.assertEqual(db.query(StripeSellerSecurityEvent).count(),1)
                    # Refreshing provider capabilities must not clear a legal hold.
                    row.charges_enabled=row.payouts_enabled=True
                with patch.dict(os.environ,{"STRIPE_TEST_SECURITY_HOLD_ENABLED":"NO"}):
                    self.assertFalse(self.client.get("/demo/me/events/41/stripe-checkout").json()["available"])
                    self.assertEqual(self.client.post("/demo/me/events/41/stripe-checkout",json={}).status_code,409)

    def test_checkout_rejects_client_supplied_payment_fields(self):
        for extra in ({"amount":1},{"currency":"EUR"},{"connected_account":"acct_foreign123456789"},{"return_url":"https://example.invalid"}):
            self.assertEqual(self.client.post("/demo/me/events/41/stripe-checkout",json=extra).status_code,422)
        self.assertEqual(self.client.post("/demo/stripe/connect/webhook",content=b"x"*(128*1024+1)).status_code,413)

    def test_checkout_rejects_tampered_contract_and_qa_acceptance(self):
        with self.sessions.begin() as db:
            db.get(OrganizerContractVersion, 1).body = "Changed without approval"
        self.assertFalse(self.client.get("/demo/me/events/41/stripe-checkout").json()["available"])
        with self.sessions.begin() as db:
            db.get(OrganizerContractVersion, 1).body = "Test agreement"
            db.get(OrganizerContractAcceptance, 1).signature_method = "qa_session_ack"
        self.assertFalse(self.client.get("/demo/me/events/41/stripe-checkout").json()["available"])

    def test_checkout_rejects_legacy_acceptance_without_evidence(self):
        with self.sessions.begin() as db:
            db.query(ContractEvidence).delete()
        self.assertFalse(self.client.get("/demo/me/events/41/stripe-checkout").json()["available"])

    def test_checkout_rejects_revoked_signatory(self):
        with self.sessions.begin() as db:
            db.get(ContractSigningApproval, 1).revoked_at=datetime.now(timezone.utc)
        self.assertFalse(self.client.get("/demo/me/events/41/stripe-checkout").json()["available"])

    def test_checkout_rechecks_account_when_resuming_session(self):
        first = self.client.post("/demo/me/events/41/stripe-checkout", json={})
        self.assertEqual(first.status_code, 201, first.text)
        with patch("demo_stripe_api.account_ready", return_value=False), \
             patch("demo_stripe_api.retrieve_session") as lookup:
            second = self.client.post("/demo/me/events/41/stripe-checkout", json={})
            self.assertEqual(second.status_code, 503)
            lookup.assert_not_called()

    def test_qa_checkout_defers_local_legal_review_without_weakening_stripe(self):
        with self.sessions.begin() as db:
            db.get(OrganizerFinanceProfile, self.owner_id).verified_at = None
            db.query(ContractEvidence).delete()
            db.query(ContractSigningApproval).delete()
            db.query(OrganizerContractAcceptance).delete()
            db.query(OrganizerContractVersion).delete()
        self.assertFalse(self.client.get("/demo/me/events/41/stripe-checkout").json()["available"])
        with patch("demo_qa_access.qa_relaxed_auth", return_value=True):
            self.assertTrue(self.client.get("/demo/me/events/41/stripe-checkout").json()["available"])
            with patch("demo_stripe_api.account_ready", return_value=False):
                self.assertEqual(self.client.post("/demo/me/events/41/stripe-checkout",json={}).status_code,409)
            self.assertEqual(self.client.post("/demo/me/events/41/stripe-checkout",json={}).status_code,201)
        self.assertFalse(self.client.get("/demo/me/events/41/stripe-checkout").json()["available"])

    def test_qa_checkout_still_requires_entered_seller_identity(self):
        with self.sessions.begin() as db:
            profile=db.get(OrganizerFinanceProfile, self.owner_id)
            profile.verified_at=None
            profile.ico=None
        with patch("demo_qa_access.qa_relaxed_auth", return_value=True):
            result = self.client.get("/demo/me/events/41/stripe-checkout").json()
            self.assertFalse(result["available"])
            self.assertEqual(result["unavailable_reason"], "seller_billing_identity_missing")

    def test_qa_checkout_uses_live_stripe_status_when_local_flags_are_stale(self):
        # This is the actual post-onboarding QA case: Stripe verifies the
        # merchant after TicketTreat seeded its local flags as False.
        with self.sessions.begin() as db:
            profile = db.get(OrganizerFinanceProfile, self.owner_id)
            profile.charges_enabled = False
            profile.payouts_enabled = False
            profile.verified_at = None
            db.query(OrganizerContractAcceptance).delete()
            db.query(OrganizerContractVersion).delete()
        self.assertFalse(self.client.get("/demo/me/events/41/stripe-checkout").json()["available"])
        with patch("demo_qa_access.qa_relaxed_auth", return_value=True):
            with patch("demo_stripe_api.account_ready", return_value=False):
                result = self.client.get("/demo/me/events/41/stripe-checkout").json()
                self.assertFalse(result["available"])
                self.assertEqual(result["unavailable_reason"], "stripe_provider_not_ready")
                self.assertEqual(self.client.post("/demo/me/events/41/stripe-checkout", json={}).status_code,409)
            result = self.client.get("/demo/me/events/41/stripe-checkout").json()
            self.assertTrue(result["available"])
            self.assertIsNone(result["unavailable_reason"])
            self.assertEqual(self.client.post("/demo/me/events/41/stripe-checkout", json={}).status_code,201)
        with self.sessions() as db:
            profile = db.get(OrganizerFinanceProfile, self.owner_id)
            self.assertFalse(profile.charges_enabled)
            self.assertFalse(profile.payouts_enabled)
            self.assertIsNone(profile.verified_at)

    @staticmethod
    def signed(event_type, event_id, data):
        return {"id": event_id, "account": CONNECTED, "livemode": False,
                "type": event_type, "data": {"object": data}}

    def paid_session(self, attempt):
        return {"id": SESSION, "object": "checkout.session", "livemode": False,
            "mode": "payment", "status": "complete", "payment_status": "paid",
            "client_reference_id": attempt, "currency": "czk", "amount_total": 12990,
            "payment_intent": PI, "metadata": {"tt_attempt": attempt,
                 "tt_event": "41", "tt_guest": "2", "tt_owner": "7"}}

    def test_buyer_terms_gate_and_private_durable_copy(self):
        from demo_buyer_terms import digest, parse_snapshot, render_copy
        with self.sessions.begin() as db:
            db.get(Event,41).location="CI venue"
            db.add(WebAccount(id=9,email="buyer@example.invalid",password_hash="synthetic",
                first_name="Buyer",last_name="Test",guest_id=self.guest_id))
            db.add(VerifiedEmail(account_id=9,verified_at=datetime.now(timezone.utc)))
        env={"TT_BUYER_TERMS_TEST_REQUIRED":"YES","TT_BUYER_TEST_TERMS_APPROVED":"YES",
            "TT_BUYER_TEST_TERMS_EVENT_ID":"41","TT_BUYER_TEST_TERMS_VERSION":"ci-buyer",
            "TT_BUYER_TEST_TERMS_CS_BODY":"Pouze test","TT_BUYER_TEST_TERMS_EN_BODY":"Test only",
            "TT_BUYER_TEST_TERMS_CS_SHA256":digest("Pouze test"),
            "TT_BUYER_TEST_TERMS_EN_SHA256":digest("Test only"),"EMAIL_FROM":"test@example.invalid"}
        with patch.dict(os.environ,env):
            result=self.client.get("/demo/me/events/41/stripe-checkout").json()
            self.assertTrue(result["available"],result)
            offer=result["purchase_offer"]
            self.assertEqual(offer["amount_minor"],12990)
            self.assertEqual(self.client.post("/demo/me/events/41/stripe-checkout",json={}).status_code,409)
            self.assertEqual(self.client.post("/demo/me/events/41/stripe-checkout",json={"confirm_purchase_terms":True,"terms_quote_sha256":"0"*64}).status_code,409)
            payload={"language":"cs","confirm_purchase_terms":True,"terms_quote_sha256":offer["quote_sha256"]}
            created=self.client.post("/demo/me/events/41/stripe-checkout",json=payload)
            self.assertEqual(created.status_code,201,created.text)
            with self.sessions() as db:
                row=db.query(StripeCheckoutAttempt).one()
                attempt=row.attempt_id
                self.assertEqual(parse_snapshot(row)["language"],"cs")
            # An updated approved body must never be attached to a previously created session.
            with patch.dict(os.environ,{"TT_BUYER_TEST_TERMS_CS_BODY":"Nový test",
                    "TT_BUYER_TEST_TERMS_CS_SHA256":digest("Nový test")}):
                self.assertEqual(self.client.post("/demo/me/events/41/stripe-checkout",json=payload).status_code,409)
            signed=self.signed("checkout.session.completed","evt_buyer_terms_ci",{"id":SESSION,"client_reference_id":attempt})
            with patch("demo_stripe_api.signed_event",return_value=signed), \
                 patch("demo_stripe_api.retrieve_session",return_value=self.paid_session(attempt)), \
                 patch("demo_email.configured",return_value=True),patch("demo_email.queue_event_reminder"):
                response=self.client.post("/demo/stripe/connect/webhook",data=b"signed")
                self.assertEqual(response.status_code,200,response.text)
                self.assertEqual(self.client.post("/demo/stripe/connect/webhook",data=b"signed").status_code,200)
            path=f"/demo/me/payments/{attempt}/purchase-terms"
            own=self.client.get(path)
            self.assertEqual(own.status_code,200,own.text)
            self.assertIn("Pouze test",own.json()["text"])
            self.assertIn("TEST",own.json()["text"])
            self.app.dependency_overrides[self.guest_dependency]=lambda:SimpleNamespace(id=999)
            self.assertEqual(self.client.get(path).status_code,404)
            self.app.dependency_overrides.clear()
            with self.sessions() as db:
                queued=db.query(EmailOutbox).filter_by(kind="buyer_contract_copy").one()
                self.assertIsNone(queued.notice_id)
                self.assertEqual(queued.recipient,"buyer@example.invalid")
                copy=render_copy(queued,db)
                self.assertTrue(copy["attachments"][0]["filename"].endswith(".txt"))
                db.get(WebAccount,9).email="changed@example.invalid"
                self.assertIsNone(render_copy(queued,db))

    def test_checkout_confirm_duplicate_refund_exact_once(self):
        self.assertEqual(self.client.get("/demo/me/payments").json()["payments"], [])
        created = self.client.post("/demo/me/events/41/stripe-checkout",json={"language":"en"})
        self.assertEqual(created.status_code,201,created.text)
        self.assertEqual(created.json()["connected_account"], CONNECTED)
        self.assertIn("_secret_", created.json()["client_secret"])
        with patch("demo_stripe_api.retrieve_session",return_value={
              "id": SESSION, "client_secret": SESSION + "_secret_" + "a" * 30,
              "ui_mode":"embedded_page", "mode":"payment", "livemode":False}), \
             patch("demo_stripe_provider.publishable_key",return_value="pk_test_" + "k" * 30):
            again = self.client.post("/demo/me/events/41/stripe-checkout",json={})
        self.assertEqual(again.status_code,201,again.text)
        with self.sessions() as db:
            attempts = db.query(StripeCheckoutAttempt).all()
            self.assertEqual(len(attempts),1)
            self.assertEqual(active_hold_count(db,41),1)
            attempt = attempts[0].attempt_id
        signed = self.signed("checkout.session.completed","evt_checkout_1",
                             {"id":SESSION,"client_reference_id":attempt})
        with patch("demo_stripe_api.signed_event",return_value=signed), \
             patch("demo_stripe_api.retrieve_session",return_value=self.paid_session(attempt)), \
             patch("demo_email.queue_email"), patch("demo_email.queue_event_reminder"):
            ok = self.client.post("/demo/stripe/connect/webhook",data=b"signed")
            self.assertEqual(ok.status_code,200,ok.text)
            duplicate = self.client.post("/demo/stripe/connect/webhook",data=b"signed")
            self.assertEqual(duplicate.status_code,200,duplicate.text)
        with self.sessions() as db:
            self.assertEqual(db.query(main.DemoTicket).count(),1)
            ticket = db.query(main.DemoTicket).one()
            self.assertEqual((ticket.payment_status,ticket.payment_provider),("paid","stripe_connect"))
            self.assertEqual(db.query(FinanceLedgerEntry).count(),1)
            self.assertEqual(db.query(FinanceLedgerEntry).one().amount_minor,12990)
            self.assertEqual(db.query(FinanceDocument).count(),1)
            self.assertEqual(db.query(FinanceDocument).one().kind,"payment_confirmation")
            self.assertEqual(db.query(FinanceDocumentPayload).count(),1)
        receipt = self.client.get("/demo/me/events/41/payment-confirmation")
        self.assertEqual(receipt.status_code,200,receipt.text[:300] if receipt.status_code!=200 else "")
        self.assertTrue(receipt.content.startswith(b"%PDF-"))
        self.assertEqual(receipt.headers["cache-control"],"private, no-store")
        history = self.client.get("/demo/me/payments")
        self.assertEqual(history.status_code,200,history.text)
        self.assertEqual(len(history.json()["payments"]),1)
        purchase = history.json()["payments"][0]
        self.assertEqual(purchase["id"],attempt)
        self.assertEqual((purchase["status"],purchase["amount_minor"],purchase["refunded_minor"]),
                         ("paid",12990,0))
        self.assertEqual(purchase["event_title"],"Test Concert")
        self.assertFalse(purchase["refunds"])
        payment_doc = purchase["payment_document"]["id"]
        download_path = f"/demo/me/payments/{attempt}/documents/{payment_doc}"
        self.assertEqual(self.client.get(download_path).status_code,200)
        self.assertTrue(self.client.get(download_path).content.startswith(b"%PDF-"))
        self.assertEqual(self.client.get(download_path).headers["cache-control"],"private, no-store")
        self.assertEqual(self.client.get(f"/demo/me/payments/{attempt}/documents/999999").status_code,404)
        self.assertEqual(self.client.get("/demo/me/payments?limit=0").status_code,422)
        self.app.dependency_overrides[self.guest_dependency] = lambda: SimpleNamespace(id=999)
        self.assertEqual(self.client.get("/demo/me/events/41/payment-confirmation").status_code, 404)
        self.assertEqual(self.client.get("/demo/me/payments").json()["payments"],[])
        self.assertEqual(self.client.get(download_path).status_code,404)
        self.app.dependency_overrides.clear()
        # A later security hold must not suppress a legitimate refund receipt.
        with self.sessions.begin() as db:
            profile=db.get(OrganizerFinanceProfile,self.owner_id)
            profile.verified_at=None
            profile.verified_payout_sha256=None
            profile.legal_name="Changed profile (simulated corruption)"
        charge = {"id":"ch_ci", "object":"charge", "livemode":False,
                  "currency":"czk", "payment_intent":PI,
                  "amount":12990,"amount_refunded":12990}
        refund = self.signed("charge.refunded","evt_refund_1",
                             {"id":"ch_ci", "payment_intent":PI})
        with patch("demo_stripe_api.signed_event",return_value=refund), \
             patch("demo_stripe_api.retrieve_charge",return_value=charge):
            response = self.client.post("/demo/stripe/connect/webhook",data=b"signed")
            self.assertEqual(response.status_code,200,response.text)
            self.assertEqual(self.client.post("/demo/stripe/connect/webhook",data=b"signed").status_code,200)
        with self.sessions() as db:
            entries = db.query(FinanceLedgerEntry).order_by(FinanceLedgerEntry.id).all()
            self.assertEqual([x.amount_minor for x in entries],[12990,-12990])
            self.assertEqual(db.query(main.DemoTicket).one().ticket_status,"cancelled")
            self.assertEqual(db.query(StripeCheckoutAttempt).one().status,"refunded")
            self.assertEqual([r.kind for r in db.query(FinanceDocument).order_by(FinanceDocument.id)],
                             ["payment_confirmation","refund_confirmation"])
            self.assertTrue(all("Concert Seller s.r.o." in p.snapshot_json for p in db.query(FinanceDocumentPayload).all()))
        after_refund = self.client.get("/demo/me/payments")
        self.assertEqual(after_refund.status_code,200,after_refund.text)
        purchase = after_refund.json()["payments"][0]
        self.assertEqual((purchase["status"],purchase["refunded_minor"]),("refunded",12990))
        self.assertEqual(len(purchase["refunds"]),1)
        self.assertEqual(purchase["refunds"][0]["amount_minor"],12990)
        refund_doc = purchase["refunds"][0]["document"]["id"]
        self.assertTrue(self.client.get(
            f"/demo/me/payments/{attempt}/documents/{refund_doc}").content.startswith(b"%PDF-"))
        self.app.dependency_overrides[self.guest_dependency] = lambda: SimpleNamespace(id=999)
        self.assertEqual(self.client.get(
            f"/demo/me/payments/{attempt}/documents/{refund_doc}").status_code,404)
        self.app.dependency_overrides.clear()

    def test_cancellation_and_late_completion_do_not_invent_refund(self):
        from demo_stripe_payments import flag_cancelled_paid_ticket
        self.assertEqual(self.client.post("/demo/me/events/41/stripe-checkout",json={}).status_code,201)
        with self.sessions() as db:
            attempt=db.query(StripeCheckoutAttempt).one().attempt_id
        for event_id in ("evt_paid_first","evt_paid_replay"):
            if event_id=="evt_paid_replay":
                with self.sessions.begin() as db:
                    ticket=db.query(main.DemoTicket).one()
                    ticket.ticket_status="cancelled"
                    flag_cancelled_paid_ticket(db,ticket)
                    self.assertEqual(ticket.payment_status,"paid")
            signed=self.signed("checkout.session.completed",event_id,
                               {"id":SESSION,"client_reference_id":attempt})
            with patch("demo_stripe_api.signed_event",return_value=signed), \
                 patch("demo_stripe_api.retrieve_session",return_value=self.paid_session(attempt)), \
                 patch("demo_email.queue_email"), patch("demo_email.queue_event_reminder"):
                self.assertEqual(self.client.post("/demo/stripe/connect/webhook",data=b"signed").status_code,200)
        with self.sessions() as db:
            self.assertEqual(db.query(StripeCheckoutAttempt).one().status,"needs_review")
            self.assertEqual(db.query(main.DemoTicket).one().ticket_status,"cancelled")
            self.assertEqual(db.query(FinanceLedgerEntry).count(),1)
        charge={"id":"ch_cancel_ci","object":"charge","livemode":False,
                "currency":"czk","payment_intent":PI,"amount":12990,"amount_refunded":12990}
        refund=self.signed("charge.refunded","evt_cancel_refund",{"id":"ch_cancel_ci","payment_intent":PI})
        with patch("demo_stripe_api.signed_event",return_value=refund), \
             patch("demo_stripe_api.retrieve_charge",return_value=charge):
            self.assertEqual(self.client.post("/demo/stripe/connect/webhook",data=b"signed").status_code,200)
        late=self.signed("checkout.session.async_payment_succeeded","evt_after_refund",
                         {"id":SESSION,"client_reference_id":attempt})
        with patch("demo_stripe_api.signed_event",return_value=late), \
             patch("demo_stripe_api.retrieve_session",return_value=self.paid_session(attempt)):
            self.assertEqual(self.client.post("/demo/stripe/connect/webhook",data=b"signed").status_code,200)
        with self.sessions() as db:
            self.assertEqual(db.query(StripeCheckoutAttempt).one().status,"refunded")
            self.assertEqual(db.query(main.DemoTicket).one().payment_status,"refunded")
            self.assertEqual(db.query(main.DemoTicket).one().ticket_status,"cancelled")
            self.assertEqual(db.query(FinanceLedgerEntry).count(),2)

    def test_verified_dispute_freezes_ticket_without_false_refund(self):
        self.assertEqual(self.client.post("/demo/me/events/41/stripe-checkout",json={}).status_code,201)
        with self.sessions() as db:
            attempt = db.query(StripeCheckoutAttempt).one().attempt_id
        paid = self.signed("checkout.session.completed", "evt_checkout_dispute",
                           {"id": SESSION, "client_reference_id": attempt})
        with patch("demo_stripe_api.signed_event", return_value=paid), \
             patch("demo_stripe_api.retrieve_session", return_value=self.paid_session(attempt)), \
             patch("demo_email.queue_email"), patch("demo_email.queue_event_reminder"):
            self.assertEqual(self.client.post("/demo/stripe/connect/webhook",data=b"signed").status_code,200)
        dispute = self.signed("charge.dispute.created", "evt_dispute_1",
                              {"id":"dp_ci123456", "charge":"ch_ci123456"})
        with patch("demo_stripe_api.signed_event", return_value=dispute), \
             patch("demo_stripe_api.retrieve_dispute", return_value={
                 "id":"dp_ci123456", "charge":"ch_ci123456", "livemode":False}), \
             patch("demo_stripe_api.retrieve_charge", return_value={
                 "id":"ch_ci123456", "payment_intent":PI, "livemode":False}):
            self.assertEqual(self.client.post("/demo/stripe/connect/webhook",data=b"signed").status_code,200)
            self.assertEqual(self.client.post("/demo/stripe/connect/webhook",data=b"signed").status_code,200)
        with self.sessions() as db:
            self.assertEqual(db.query(StripeCheckoutAttempt).one().status,"needs_review")
            self.assertEqual(db.query(main.DemoTicket).one().ticket_status,"cancelled")
            self.assertEqual([e.amount_minor for e in db.query(FinanceLedgerEntry).all()],[12990])
            self.assertEqual(db.query(StripeWebhookReceipt).count(),2)
        review=self.client.get("/demo/me/payments").json()["payments"][0]
        self.assertEqual(review["status"],"needs_review")
        self.assertEqual(review["refunded_minor"],0)

    def test_payment_history_tracks_incremental_refunds_without_duplicates(self):
        self.assertEqual(self.client.post("/demo/me/events/41/stripe-checkout",json={}).status_code,201)
        with self.sessions() as db:
            attempt=db.query(StripeCheckoutAttempt).one().attempt_id
        paid=self.signed("checkout.session.completed","evt_paid_partial",
                         {"id":SESSION,"client_reference_id":attempt})
        with patch("demo_stripe_api.signed_event",return_value=paid), \
             patch("demo_stripe_api.retrieve_session",return_value=self.paid_session(attempt)), \
             patch("demo_email.queue_email"), patch("demo_email.queue_event_reminder"):
            self.assertEqual(self.client.post("/demo/stripe/connect/webhook",data=b"signed").status_code,200)
        for count,total in enumerate((3000,7500),start=1):
            charge={"id":"ch_partial_ci", "object":"charge","livemode":False,
                    "currency":"czk","payment_intent":PI,"amount":12990,
                    "amount_refunded":total}
            refund=self.signed("charge.refunded",f"evt_partial_{count}",
                               {"id":"ch_partial_ci","payment_intent":PI})
            with patch("demo_stripe_api.signed_event",return_value=refund), \
                 patch("demo_stripe_api.retrieve_charge",return_value=charge):
                self.assertEqual(self.client.post("/demo/stripe/connect/webhook",data=b"signed").status_code,200)
                self.assertEqual(self.client.post("/demo/stripe/connect/webhook",data=b"signed").status_code,200)
            result=self.client.get("/demo/me/payments").json()["payments"][0]
            self.assertEqual(result["status"],"partially_refunded")
            self.assertEqual(result["refunded_minor"],total)
            self.assertEqual(len(result["refunds"]),count)
            self.assertTrue(all(refund_item["document"] for refund_item in result["refunds"]))
        self.assertEqual([item["amount_minor"] for item in result["refunds"]],[3000,4500])
        with self.sessions() as db:
            self.assertEqual(db.query(main.DemoTicket).one().ticket_status,"active")
            self.assertEqual(db.query(FinanceLedgerEntry).count(),3)

    def test_failed_provider_check_keeps_no_ticket_or_ledger(self):
        with patch("demo_stripe_api.account_ready",return_value=False):
            response = self.client.post("/demo/me/events/41/stripe-checkout",json={})
        self.assertEqual(response.status_code,503,response.text)
        with self.sessions() as db:
            self.assertEqual(db.query(main.DemoTicket).count(),0)
            self.assertEqual(db.query(FinanceLedgerEntry).count(),0)
            self.assertEqual(db.query(StripeCheckoutAttempt).one().status,"creating")

    def test_late_paid_webhook_is_audited_but_does_not_issue_qr(self):
        self.assertEqual(self.client.post("/demo/me/events/41/stripe-checkout",json={}).status_code,201)
        with self.sessions.begin() as db:
            row=db.query(StripeCheckoutAttempt).one()
            attempt=row.attempt_id
            row.created_at=datetime.now(timezone.utc)-timedelta(hours=2)
            row.expires_at=datetime.now(timezone.utc)-timedelta(seconds=5)
            # No new user can claim a paid ticket just because this expired.
        event=self.signed("checkout.session.completed","evt_checkout_late",
                          {"id":SESSION,"client_reference_id":attempt})
        with patch("demo_stripe_api.signed_event",return_value=event), \
             patch("demo_stripe_api.retrieve_session",return_value=self.paid_session(attempt)):
            response=self.client.post("/demo/stripe/connect/webhook",content=b"signed")
        self.assertEqual(response.status_code,200,response.text)
        with self.sessions() as db:
            row=db.query(StripeCheckoutAttempt).one()
            self.assertEqual((row.status,row.review_reason),("needs_review","hold_expired"))
            self.assertEqual(db.query(main.DemoTicket).count(),0)
            self.assertEqual(db.query(FinanceLedgerEntry).one().amount_minor,12990)

    def test_webhook_cannot_bind_unknown_session_to_unbound_order(self):
        self.assertEqual(self.client.post("/demo/me/events/41/stripe-checkout",json={}).status_code,201)
        with self.sessions.begin() as db:
            row=db.query(StripeCheckoutAttempt).one()
            attempt=row.attempt_id
            row.session_id=None
            row.status="creating"
        event=self.signed("checkout.session.completed","evt_unbound_attempt",
                          {"id":SESSION,"client_reference_id":attempt})
        with patch("demo_stripe_api.signed_event",return_value=event), \
             patch("demo_stripe_api.retrieve_session") as provider:
            reply=self.client.post("/demo/stripe/connect/webhook",content=b"signed")
            self.assertEqual(reply.status_code,409,reply.text)
            provider.assert_not_called()
        with self.sessions() as db:
            self.assertIsNone(db.query(StripeCheckoutAttempt).one().session_id)
            self.assertEqual(db.query(FinanceLedgerEntry).count(),0)
            self.assertEqual(db.query(main.DemoTicket).count(),0)

    def test_wrong_checkout_metadata_fails_without_sale(self):
        self.assertEqual(self.client.post("/demo/me/events/41/stripe-checkout",json={}).status_code,201)
        with self.sessions() as db:
            attempt=db.query(StripeCheckoutAttempt).one().attempt_id
        tampered=self.paid_session(attempt)
        tampered["metadata"]["tt_guest"]="999"
        signed=self.signed("checkout.session.completed","evt_wrong_guest",
                           {"id":SESSION,"client_reference_id":attempt})
        with patch("demo_stripe_api.signed_event",return_value=signed), \
             patch("demo_stripe_api.retrieve_session",return_value=tampered):
            response=self.client.post("/demo/stripe/connect/webhook",content=b"signed")
        self.assertEqual(response.status_code,400,response.text)
        with self.sessions() as db:
            self.assertEqual(db.query(main.DemoTicket).count(),0)
            self.assertEqual(db.query(FinanceLedgerEntry).count(),0)


if __name__ == "__main__":
    unittest.main()
