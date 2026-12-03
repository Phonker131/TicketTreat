"""Concurrent checkout capacity on disposable PostgreSQL; no provider network."""
import os
import secrets
import unittest
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import patch

if not os.getenv("DATABASE_URL","").endswith("/tickettreat_ci"):
    raise RuntimeError("Only disposable CI database permitted")

from fastapi.testclient import TestClient
from db.session import SessionLocal
from demo_finance import OrganizerFinanceProfile
from demo_roles import EventOwnership
from demo_stripe_payments import StripeCheckoutAttempt, active_hold_count
from integration_pilot_ops import account_with_session
import main

class ConcurrentStripeCapacity(unittest.TestCase):
    def test_two_buyers_cannot_reserve_the_last_seat(self):
        account="acct_"+secrets.token_hex(12)
        with SessionLocal() as db:
            owner,_,_,_=account_with_session(db,"organizer")
            _,_,_,first=account_with_session(db)
            _,_,_,second=account_with_session(db)
            event=main.Event(title="CI last seat",location="CI venue",price=Decimal("100"),
                currency="CZK",max_participants=1,starts_at=datetime.now(timezone.utc).replace(tzinfo=None)+timedelta(days=2))
            db.add(event);db.flush()
            event_id=event.id
            db.add(EventOwnership(event_id=event_id,owner_account_id=owner.id))
            db.add(OrganizerFinanceProfile(owner_account_id=owner.id,stripe_account_id=account,
                    legal_name="CI seller",ico="00177041",vat_status="non_payer"))
            db.commit()
        start=Barrier(2)
        def provider(expected,**kwargs):
            sid="cs_test_"+expected.attempt_id
            return {"id":sid,"client_secret":sid+"_secret_"+"a"*32,
                    "connected_account":account,"publishable_key":"pk_test_"+"b"*32}
        def attempt(client,headers):
            start.wait(timeout=10)
            return client.post(f"/demo/me/events/{event_id}/stripe-checkout",headers=headers,json={})
        # Deliberately isolate capacity from legal/provider readiness; those
        # have their own integration tests. No real credentials or network.
        with patch.dict(os.environ,{"TT_BUYER_TERMS_TEST_REQUIRED":"NO"}), \
             patch("demo_stripe_api.mode",return_value="test"), \
             patch("demo_stripe_api._checkout_readiness",return_value=(True,None)), \
             patch("demo_stripe_api.account_ready",return_value=True), \
             patch("demo_stripe_api.create_session",side_effect=provider) as create, \
             TestClient(main.app) as client, ThreadPoolExecutor(max_workers=2) as pool:
            jobs=[pool.submit(attempt,client,auth) for auth in (first,second)]
            responses=[job.result(timeout=30) for job in jobs]
            self.assertCountEqual([r.status_code for r in responses],[201,409],
                                  [r.text for r in responses])
            self.assertEqual(next(r for r in responses if r.status_code==409).json()["detail"],"event_full")
            self.assertEqual(create.call_count,1)
        with SessionLocal() as db:
            self.assertEqual(db.query(StripeCheckoutAttempt).filter_by(event_id=event_id).count(),1)
            self.assertEqual(active_hold_count(db,event_id),1)
            self.assertEqual(db.query(main.DemoTicket).filter_by(event_id=event_id).count(),0)
