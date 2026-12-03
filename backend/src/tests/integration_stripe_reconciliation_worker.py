"""Periodic reconciliation tests against disposable PostgreSQL only."""
import os
import secrets
import unittest
from datetime import datetime, timezone, timedelta
from unittest.mock import patch

if not os.getenv("DATABASE_URL","").endswith("/tickettreat_ci"):
    raise RuntimeError("Only disposable CI database permitted")

import main
from db.session import SessionLocal
from integration_pilot_ops import account_with_session
from demo_finance import OrganizerFinanceProfile, StripeReconciliationRun, StripeBalanceEvidence, FinanceLedgerEntry, FinanceAccessAudit
from demo_stripe_reconciliation_worker import reconcile_once, periods


class ScheduledReconciliationIntegration(unittest.TestCase):
    def test_scoped_idempotent_read_only_worker(self):
        with SessionLocal() as db:
            owner,_,_,_=account_with_session(db,"organizer")
            owner_id=owner.id
            account="acct_"+secrets.token_hex(12)
            db.add(OrganizerFinanceProfile(owner_account_id=owner_id,
                stripe_account_id=account,ico="00177041",legal_name="CI seller",
                vat_status="non_payer"))
            db.commit()
        env={"STRIPE_PILOT_RECONCILIATION_ENABLED":"YES","APP_ENV":"production",
             "DEMO_ISOLATED_API":"true","STRIPE_PILOT_OWNER_ID":str(owner_id),
             "STRIPE_PILOT_CONNECTED_ACCOUNT":account,"STRIPE_PILOT_SELLER_ICO":"00177041",
             "STRIPE_PILOT_SELLER_NAME":"CI seller","STRIPE_PILOT_NEW_SALES":"NO"}
        now=datetime.now(timezone.utc)
        self.assertEqual(len(periods(now)),2)
        with patch.dict(os.environ,env), patch("demo_stripe_provider.mode",return_value="live"), \
             patch("demo_stripe_reconciliation.fetch_balance_statement",return_value=([],True)) as balance, \
             patch("demo_stripe_reconciliation.fetch_payout_statement",return_value=([],True)) as payouts:
            self.assertEqual(reconcile_once(SessionLocal,now),"recorded")
            self.assertEqual(balance.call_count,2)
            self.assertEqual(payouts.call_count,2)
            self.assertTrue(all(c.args[0]==account for c in balance.call_args_list))
            self.assertEqual(reconcile_once(SessionLocal,now+timedelta(minutes=1)),"not_due")
            self.assertEqual(balance.call_count,2)
            with patch.dict(os.environ,{"STRIPE_PILOT_CONNECTED_ACCOUNT":"acct_wrong123456789"}):
                self.assertEqual(reconcile_once(SessionLocal,now),"seller_mismatch")
            with patch.dict(os.environ,{"STRIPE_PILOT_RECONCILIATION_ENABLED":"NO"}):
                self.assertEqual(reconcile_once(SessionLocal,now),"disabled")
            self.assertEqual(balance.call_count,2)
        with SessionLocal() as db:
            self.assertEqual(db.query(StripeReconciliationRun).filter_by(owner_account_id=owner_id).count(),2)
            self.assertEqual(db.query(FinanceLedgerEntry).filter_by(owner_account_id=owner_id).count(),0)
            self.assertEqual(db.query(StripeBalanceEvidence).filter_by(owner_account_id=owner_id).count(),0)
            self.assertEqual(db.query(FinanceAccessAudit).filter_by(owner_account_id=owner_id,actor_account_id=0,
                action="stripe_statement_automatic").count(),2)


    def test_partial_evidence_and_provider_failure_alert_without_changing_ledger(self):
        from demo_stripe_sandbox import StripeSandboxError
        with SessionLocal() as db:
            owner,_,_,_=account_with_session(db,"organizer")
            owner_id=owner.id
            account="acct_"+secrets.token_hex(12)
            db.add(OrganizerFinanceProfile(owner_account_id=owner_id,
                stripe_account_id=account,ico="00177041",legal_name="CI alert seller",
                vat_status="non_payer"))
            db.commit()
        env={"STRIPE_PILOT_RECONCILIATION_ENABLED":"YES","APP_ENV":"production",
             "DEMO_ISOLATED_API":"true","STRIPE_PILOT_OWNER_ID":str(owner_id),
             "STRIPE_PILOT_CONNECTED_ACCOUNT":account,"STRIPE_PILOT_SELLER_ICO":"00177041",
             "STRIPE_PILOT_SELLER_NAME":"CI alert seller","STRIPE_PILOT_NEW_SALES":"NO"}
        now=datetime.now(timezone.utc)
        with patch.dict(os.environ,env), patch("demo_stripe_provider.mode",return_value="live"), \
             patch("demo_stripe_reconciliation.fetch_balance_statement",return_value=([],False)) as balance, \
             patch("demo_stripe_reconciliation.fetch_payout_statement",return_value=([],True)), \
             patch("demo_stripe_reconciliation_worker._notify") as notify:
            self.assertEqual(reconcile_once(SessionLocal,now),"recorded")
            self.assertEqual(notify.call_count,2)
            self.assertTrue(all(c.args[1:]==(owner_id,"stripe_reconcile_review") for c in notify.call_args_list))
            notify.reset_mock()
            balance.side_effect=StripeSandboxError("stripe_provider_unavailable")
            self.assertEqual(reconcile_once(SessionLocal,now+timedelta(hours=7)),"failed")
            notify.assert_called_once_with(SessionLocal,owner_id,"stripe_reconcile_error")
        with SessionLocal() as db:
            runs=db.query(StripeReconciliationRun).filter_by(owner_account_id=owner_id).all()
            self.assertEqual(len(runs),2)
            self.assertTrue(all(not row.provider_complete for row in runs))
            self.assertEqual(db.query(FinanceLedgerEntry).filter_by(owner_account_id=owner_id).count(),0)
