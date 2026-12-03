"""Opt-in, read-only periodic reconciliation of the one pinned live seller.

No charge, refund, payout, admission or tax mutation. A missing/invalid
configuration skips work. PostgreSQL transaction advisory lock and persisted
run timestamps prevent duplicate work across instances/restarts.
"""
from datetime import datetime, timedelta, timezone
import logging
import os
import re
import secrets
import threading
from sqlalchemy import text

LOG = logging.getLogger("tickettreat.stripe.reconciliation")
INTERVAL = timedelta(hours=6)
POLL_SECONDS = 900


def enabled() -> bool:
    return (os.getenv("STRIPE_PILOT_RECONCILIATION_ENABLED") == "YES"
            and os.getenv("APP_ENV","").lower() == "production"
            and os.getenv("DEMO_ISOLATED_API","").lower() in {"true","1","yes"})


def periods(now):
    from demo_finance import PRAGUE
    local = now.astimezone(PRAGUE)
    first = local.replace(day=1)
    return ((first-timedelta(days=1)).strftime("%Y-%m"), first.strftime("%Y-%m"))


def _notify(session_factory, owner, kind):
    # Reconciliation has no authority to alter sales or financial records.
    # Delivery is isolated from the evidence transaction, and no provider
    # payload, bank information or amounts are included in the alert.
    from demo_security_alerts import record_in_separate_transaction
    record_in_separate_transaction(session_factory, kind, owner,
                                   "Scheduled Stripe reconciliation", secrets.token_hex(16))


def reconcile_once(session_factory, now=None):
    if not enabled():
        return "disabled"
    from demo_finance import (OrganizerFinanceProfile, StripeReconciliationRun,
        FinanceAccessAudit, month_bounds, persist_stripe_statement)
    from demo_stripe_pilot import merchant_access_allowed
    from demo_stripe_provider import mode
    from demo_stripe_reconciliation import fetch_balance_statement, fetch_payout_statement
    from demo_stripe_sandbox import StripeSandboxError
    try:
        if mode() != "live":
            return "disabled"
    except StripeSandboxError:
        return "disabled"
    raw_owner = os.getenv("STRIPE_PILOT_OWNER_ID","")
    account = os.getenv("STRIPE_PILOT_CONNECTED_ACCOUNT","")
    if not re.fullmatch(r"[1-9][0-9]{0,9}",raw_owner) or not re.fullmatch(r"acct_[A-Za-z0-9]{8,64}",account):
        return "unconfigured"
    owner = int(raw_owner)
    if owner > 2**31-1:
        return "unconfigured"
    now = now or datetime.now(timezone.utc)
    result = "not_due"
    for period in periods(now):
        with session_factory() as db:
            if db.get_bind().dialect.name != "postgresql":
                return "unsupported_database"
            locked = db.execute(text("SELECT pg_try_advisory_xact_lock(:key)"),
                                {"key":9_100_000_000+owner}).scalar()
            if not locked:
                return "busy"
            profile = db.get(OrganizerFinanceProfile,owner)
            # Continue reading the pinned seller even after a sales/security
            # pause. No unapproved onboarding account or other tenant.
            if (not profile or profile.stripe_account_id != account or
                    not merchant_access_allowed(owner,profile.ico,profile.legal_name,account)):
                return "seller_mismatch"
            latest = db.query(StripeReconciliationRun).filter(
                StripeReconciliationRun.owner_account_id==owner,
                StripeReconciliationRun.connected_account==account,
                StripeReconciliationRun.period==period,
                StripeReconciliationRun.currency=="CZK",
            ).order_by(StripeReconciliationRun.created_at.desc()).first()
            if latest and latest.created_at >= now-INTERVAL:
                continue
            _,begin,end = month_bounds(period)
            try:
                evidence,complete = fetch_balance_statement(account,begin,end)
                payouts,payout_complete = fetch_payout_statement(account,begin,end)
                db.refresh(profile)
                if (profile.stripe_account_id != account or
                        not merchant_access_allowed(owner,profile.ico,profile.legal_name,account)):
                    return "seller_mismatch"
                run = persist_stripe_statement(db,owner=owner,connected_account=account,
                    period=period,currency="CZK",evidence=evidence,complete=complete,
                    payouts=payouts,payout_complete=payout_complete)
                # actor=0 denotes service, never an impersonated organizer.
                db.add(FinanceAccessAudit(owner_account_id=owner,actor_account_id=0,
                                         action="stripe_statement_automatic"))
                mismatch = (not complete or not payout_complete or
                    run.provider_charge_minor != run.ledger_sales_minor or
                    run.provider_refund_minor != run.ledger_refunds_minor or
                    run.payout_failed_minor > 0)
                db.commit()
                if mismatch:
                    LOG.warning("stripe_periodic_reconciliation_review_required")
                    _notify(session_factory, owner, "stripe_reconcile_review")
                result = "recorded"
            except Exception:
                db.rollback()
                # No provider response bodies, account identifiers or secrets.
                LOG.error("stripe_periodic_reconciliation_failed")
                _notify(session_factory, owner, "stripe_reconcile_error")
                return "failed"
    return result


def install_reconciliation_worker(app, session_factory):
    stop = threading.Event()
    started = False

    @app.on_event("startup")
    def start():
        nonlocal started
        if started or not enabled():
            return
        started = True
        stop.clear()

        def run():
            while not stop.is_set():
                try:
                    reconcile_once(session_factory)
                except Exception:
                    LOG.error("stripe_periodic_reconciliation_worker_failed")
                stop.wait(POLL_SECONDS)
        threading.Thread(target=run,name="stripe-pilot-reconciliation",daemon=True).start()

    @app.on_event("shutdown")
    def shutdown():
        stop.set()
