# TICKETTREAT CRITICAL — OWNER REVIEW REQUIRED
"""Stripe Connect Checkout. Signed webhooks are the *only* payment authority.

No client-supplied amount, account, order status, or redirect destination.
The Event row serializes capacity changes with free bookings and check-in.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import secrets
from datetime import timedelta, timezone
from decimal import Decimal

from fastapi import Depends, Header, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, text as sql_text
from sqlalchemy.orm import Session
from demo_stripe_pilot import config as pilot_config, scope as pilot_scope, budget as pilot_budget

from demo_stripe_sandbox import (ExpectedCheckout, StripeSandboxError, exact_minor_units,
                                  validate_paid_session, verified_refund_delta)
from demo_stripe_provider import (account_ready, create_session, embedded_session,
                                  mode, payout_destination_ready, retrieve_charge, retrieve_dispute,
                                  retrieve_session, signed_event)
from demo_stripe_payments import (StripeCheckoutAttempt, StripeWebhookReceipt, StripeSellerSecurityEvent,
                                   active_hold_count, aware, expire_event_holds, public_status, utcnow)

LOG = logging.getLogger("tickettreat.stripe")
HOLD_MINUTES = 35  # Stripe Checkout expires_at is >= 30 minutes from creation.


class CheckoutRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    language: str = Field(default="en", pattern=r"^(en|cs|ru|uk)$")
    source: str = Field(default="direct", pattern=r"^[a-z0-9_-]{1,40}$")
    terms_quote_sha256: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    confirm_purchase_terms: bool = False


def _expected(row: StripeCheckoutAttempt, session_id: str = "") -> ExpectedCheckout:
    return ExpectedCheckout(row.attempt_id, row.event_id, row.guest_id,
                            row.owner_account_id, row.connected_account,
                            row.amount_minor, row.currency, session_id or row.session_id or "")


def _config_mode() -> str:
    try:
        return mode()
    except StripeSandboxError as error:
        LOG.warning("stripe_config_disabled reason=%s", error)
        return "disabled"


def _qa_security_hold_owner(db):
    """Only a deliberately selected fixture in the isolated payments QA."""
    from demo_qa_access import qa_relaxed_auth
    from demo_roles import EventOwnership
    raw = os.getenv("STRIPE_TEST_SECURITY_HOLD_EVENT_ID", "")
    if (_config_mode() != "test" or not qa_relaxed_auth()
            or os.getenv("STRIPE_TEST_SECURITY_HOLD_ENABLED") != "YES"
            or not raw.isascii() or not raw.isdecimal() or len(raw) > 10
            or not 1 <= int(raw) <= 2**31-1):
        return None
    ownership = db.get(EventOwnership, int(raw))
    return ownership.owner_account_id if ownership else None


def _checkout_readiness(db: Session, event_id: int) -> tuple[bool, str | None]:
    """Readiness with a non-sensitive reason for isolated QA diagnostics."""
    checkout_mode = _config_mode()
    if checkout_mode == "disabled":
        return False, "stripe_mode_disabled"
    from demo_finance import (OrganizerFinanceProfile, OrganizerContractAcceptance,
                              OrganizerContractVersion, valid_czech_ico, contract_digest)
    from demo_qa_access import qa_relaxed_auth
    from demo_roles import EventOwnership
    ownership = db.get(EventOwnership, event_id)
    if ownership is None:
        return False, "event_seller_missing"
    profile = db.get(OrganizerFinanceProfile, ownership.owner_account_id)
    if profile is None or not profile.stripe_account_id:
        return False, "seller_stripe_not_connected"
    from demo_buyer_terms import required as terms_required, release as terms_release
    if terms_required(checkout_mode) and not terms_release(checkout_mode,event_id):
        return False, "buyer_terms_unapproved"
    if checkout_mode == "live":
        from demo_email import configured as email_configured
        if not email_configured():
            return False, "buyer_terms_delivery_unavailable"
        from demo_organizer_teams import valid_owner
        if not valid_owner(db, ownership.owner_account_id):
            return False, "seller_ineligible"
        pilot = pilot_config()
        if not pilot_scope(pilot, event_id=event_id, owner_id=ownership.owner_account_id,
                           account=profile.stripe_account_id, ico=profile.ico,
                           legal_name=profile.legal_name, now=utcnow()):
            return False, "pilot_sales_unavailable"
        # Require the production collaboration migration to exist; no
        # paid collaborative sales (even invited or revoked partners) in
        # this first pilot. Missing schema is a release blocker, not consent.
        if db.bind.dialect.name != "postgresql":
            return False, "pilot_database_unavailable"
        if db.execute(sql_text("SELECT to_regclass('tt_event_collaborations')")).scalar() is None:
            return False, "pilot_collaboration_schema_missing"
        if db.execute(sql_text("SELECT 1 FROM tt_event_collaborations WHERE event_id=:event LIMIT 1"),
                      {"event": event_id}).first() is not None:
            return False, "pilot_collaboration_not_supported"
        if not account_ready(profile.stripe_account_id):
            return False, "stripe_provider_not_ready"
        if (not profile.verified_payout_sha256 or profile.verified_payout_sha256 != os.getenv("STRIPE_PILOT_PAYOUT_SHA256")
                or not payout_destination_ready(profile.stripe_account_id)):
            LOG.warning("stripe_pilot_payout_destination_unverified")
            return False, "pilot_payout_destination_unverified"
    if checkout_mode == "test" and qa_relaxed_auth():
        # In the isolated sandbox, Stripe's current v2 merchant capabilities
        # are authoritative. A stale local snapshot must not force the tester
        # to repeat a completed Stripe verification or impersonate the seller
        # merely to click "Refresh Stripe readiness". Fail closed if Stripe is
        # unreachable or KYC is restricted; never alter legal approval here.
        if not profile.legal_name or not valid_czech_ico(profile.ico or ""):
            return False, "seller_billing_identity_missing"
        # A recorded QA security hold must not be bypassed by provider-ready
        # capabilities or by switching off the test event ingestion flag.
        if db.query(StripeSellerSecurityEvent.stripe_event_id).filter_by(
                owner_account_id=ownership.owner_account_id).first() and not profile.verified_at:
            return False, "sandbox_seller_security_hold"
        if not account_ready(profile.stripe_account_id):
            return False, "stripe_provider_not_ready"
        return True, None
    if not profile.legal_name or not valid_czech_ico(profile.ico or ""):
        return False, "seller_billing_identity_missing"
    if not (profile.charges_enabled and profile.payouts_enabled):
        return False, "local_capability_snapshot_not_ready"
    if not profile.verified_at:
        return False, "local_billing_review_pending"
    # Explicit release-pinned version in live mode; never accept an older or
    # QA-only agreement. Bilingual rows share the same approved version.
    required_version = os.getenv("STRIPE_LIVE_CONTRACT_VERSION", "").strip()
    if checkout_mode == "live" and not required_version:
        return False, "organizer_agreement_unpublished"
    published = db.query(OrganizerContractVersion).filter(
        OrganizerContractVersion.status == "published",
        OrganizerContractVersion.published_at.is_not(None),
        OrganizerContractVersion.published_at <= utcnow(),
    )
    latest = published.order_by(OrganizerContractVersion.published_at.desc(),
                                OrganizerContractVersion.id.desc()).first()
    if latest is None or (checkout_mode == "live" and latest.version != required_version):
        return False, "organizer_agreement_unpublished"
    from demo_econtracts import ContractEvidence, ContractSigningApproval, active_release, approved_identity, bound_evidence, operator_matches
    from demo_accounts import WebAccount
    versions = {v.language: v for v in published.filter(OrganizerContractVersion.version == latest.version).all()}
    cs, en = versions.get("cs"), versions.get("en")
    if not active_release(cs, en):
        return False, "organizer_agreement_unpublished"
    approval = db.query(ContractSigningApproval).filter_by(owner_account_id=ownership.owner_account_id,
                                                           version=latest.version).first()
    account = db.get(WebAccount, ownership.owner_account_id)
    identity = approved_identity(approval, account, profile, cs, en)
    if not identity or (checkout_mode == "live" and not operator_matches(identity)):
        return False, "organizer_agreement_approval_required"
    evidence = db.query(ContractEvidence).filter_by(owner_account_id=ownership.owner_account_id,
                                                   version=latest.version, approval_id=approval.id).first()
    if evidence:
        acceptance = db.get(OrganizerContractAcceptance, evidence.acceptance_id)
        if (bound_evidence(evidence, acceptance, approval, cs, en) and acceptance and acceptance.owner_account_id == ownership.owner_account_id
                and acceptance.signer_account_id == ownership.owner_account_id
                and acceptance.contract_id == cs.id and acceptance.contract_sha256 == cs.sha256
                and acceptance.signature_method == "web_mfa_ack"
                and acceptance.accepted_at >= cs.published_at):
            return True, None
    return False, "organizer_agreement_not_accepted"


def _buyer_offer(db, main, event, guest):
    from demo_buyer_terms import release, quote, verified_buyer_email
    from demo_finance import OrganizerFinanceProfile
    from demo_roles import EventOwnership
    if not event or not verified_buyer_email(db,guest):
        return None
    mode_now=_config_mode()
    released=release(mode_now,event.id)
    owner=db.get(EventOwnership,event.id)
    profile=db.get(OrganizerFinanceProfile,owner.owner_account_id) if owner else None
    if not released or not profile:
        return None
    pilot=pilot_config() if mode_now=="live" else None
    seller={"legal_name":profile.legal_name,"ico":profile.ico,"address":pilot.address if pilot else "TEST ONLY", "claims_email":pilot.claims_email if pilot else "TEST ONLY"}
    try:
        return quote(released,event,main.normalize_event_datetime(event.starts_at),seller,exact_minor_units(event.price,event.currency),event.currency)
    except (StripeSandboxError,AttributeError,TypeError,ValueError):
        return None


def _checkout_available(db: Session, event_id: int) -> bool:
    """Display readiness only; POST still checks Stripe before fulfillment."""
    return _checkout_readiness(db, event_id)[0]


def _process_refund(db: Session, main, signed: dict) -> dict:
    """Record provider-confirmed cumulative refunds, revoke fully refunded QR."""
    from demo_finance import FinanceLedgerEntry
    obj = (signed.get("data") or {}).get("object")
    charge_id = obj.get("id") if isinstance(obj, dict) else None
    pi = obj.get("payment_intent") if isinstance(obj, dict) else None
    if not isinstance(charge_id, str) or not isinstance(pi, str):
        raise HTTPException(400, "invalid_charge_refund_event")
    row = db.query(StripeCheckoutAttempt).filter(
        StripeCheckoutAttempt.payment_intent_id == pi,
        StripeCheckoutAttempt.connected_account == signed["account"],
    ).first()
    if row is None or row.status not in {"paid", "refunded", "needs_review"}:
        # Provider can deliver refund before the payment Session webhook.
        # A non-2xx response allows Stripe to retry after the sale is recorded.
        raise HTTPException(409, "payment_not_yet_reconciled")
    charge = retrieve_charge(row.connected_account, charge_id)
    db.query(main.Event).filter(main.Event.id == row.event_id).with_for_update().first()
    db.refresh(row)
    if db.get(StripeWebhookReceipt, signed["id"]):
        return {"received": True, "duplicate": True}
    refund_rows = db.query(FinanceLedgerEntry.amount_minor).filter(
        FinanceLedgerEntry.source == "stripe",
        FinanceLedgerEntry.owner_account_id == row.owner_account_id,
        FinanceLedgerEntry.event_id == row.event_id,
        FinanceLedgerEntry.category == "refund",
        FinanceLedgerEntry.source_key.like("charge:" + charge_id + ":%"),
    ).all()
    previous_refunded = -sum(record.amount_minor for record in refund_rows)
    try:
        delta, fully_refunded = verified_refund_delta(
            charge, charge_id=charge_id, payment_intent_id=pi,
            expected=_expected(row), previous_refunded=previous_refunded,
            livemode=mode() == "live")
    except StripeSandboxError:
        raise HTTPException(400, "refund_not_verified") from None
    if delta:
        total = previous_refunded + delta
        recorded_at = utcnow()
        db.add(FinanceLedgerEntry(
            owner_account_id=row.owner_account_id, event_id=row.event_id,
            category="refund", amount_minor=-delta,
            currency=row.currency, source="stripe",
            source_key=f"charge:{charge_id}:{total}",
            order_reference=row.attempt_id, verified_tax_minor=None,
            occurred_at=recorded_at,
        ))
        from demo_finance_documents import record_transaction_document
        event = db.get(main.Event, row.event_id)
        document = record_transaction_document(
            db, owner=row.owner_account_id, kind="refund_confirmation",
            source_key=f"charge:{charge_id}:{total}", attempt_id=row.attempt_id,
            event_title=event.title if event else f"Event #{row.event_id}",
            amount_minor=delta, currency=row.currency,
            occurred_at=recorded_at, test_mode=mode() == "test")
        if document is None:
            LOG.warning("stripe_refund_document_missing_verified_issuer attempt=%s", row.attempt_id)
    if fully_refunded:
        row.status = "refunded"
        ticket = db.query(main.DemoTicket).filter(
            main.DemoTicket.stripe_attempt_id == row.attempt_id,
        ).first()
        if ticket:
            if ticket.ticket_status == "active":
                ticket.ticket_status = "cancelled"
                ticket.cancelled_at = utcnow()
            ticket.payment_status = "refunded"
    db.add(StripeWebhookReceipt(stripe_event_id=signed["id"],
                                attempt_id=row.attempt_id, event_type="charge.refunded"))
    db.commit()
    return {"received": True}


def _process_dispute(db: Session, main, signed: dict) -> dict:
    """Independently verify and freeze disputed admission for organizer review.

    A dispute is NOT a confirmed refund, and a won/closed dispute does not
    automatically reinstate an event ticket without the seller resolving it.
    """
    obj = (signed.get("data") or {}).get("object")
    dispute_id = obj.get("id") if isinstance(obj, dict) else None
    charge_id = obj.get("charge") if isinstance(obj, dict) else None
    if not isinstance(dispute_id, str) or not isinstance(charge_id, str):
        raise HTTPException(400, "invalid_dispute_event")
    try:
        dispute = retrieve_dispute(signed["account"], dispute_id)
        charge = retrieve_charge(signed["account"], charge_id)
        if (dispute.get("id") != dispute_id or dispute.get("charge") != charge_id or
                dispute.get("livemode") is not (mode() == "live") or
                charge.get("id") != charge_id or
                charge.get("livemode") is not (mode() == "live")):
            raise StripeSandboxError("dispute_mismatch")
    except StripeSandboxError:
        raise HTTPException(400, "dispute_not_verified") from None
    row = db.query(StripeCheckoutAttempt).filter(
        StripeCheckoutAttempt.payment_intent_id == charge.get("payment_intent"),
        StripeCheckoutAttempt.connected_account == signed["account"],
    ).first()
    if row is None or row.status not in {"paid", "needs_review", "refunded"}:
        raise HTTPException(409, "dispute_payment_not_reconciled")
    db.query(main.Event).filter(main.Event.id == row.event_id).with_for_update().first()
    db.refresh(row)
    if db.get(StripeWebhookReceipt, signed["id"]):
        return {"received": True, "duplicate": True}
    if row.status != "refunded":
        row.status = "needs_review"
        row.review_reason = "stripe_dispute"
        ticket = db.query(main.DemoTicket).filter(
            main.DemoTicket.stripe_attempt_id == row.attempt_id,
        ).first()
        if ticket and ticket.ticket_status == "active":
            ticket.ticket_status = "cancelled"
            ticket.cancelled_at = utcnow()
    db.add(StripeWebhookReceipt(stripe_event_id=signed["id"],
                                attempt_id=row.attempt_id, event_type=signed["type"]))
    db.commit()
    LOG.warning("stripe_dispute_manual_review attempt=%s dispute=%s", row.attempt_id, dispute_id)
    return {"received": True, "needs_review": True}


def install_stripe_api(app, get_db, main, guest_for) -> None:
    @app.get("/demo/me/payments")
    def buyer_payment_history(
        limit: int = Query(default=20, ge=1, le=50),
        offset: int = Query(default=0, ge=0, le=10000),
        guest=Depends(guest_for), db: Session = Depends(get_db),
    ):
        """Only signed-in buyers see their verified Stripe sales and refunds.

        Never treat reservations, unpaid Checkout sessions or UI redirects as
        financial events. Provider IDs, QR tokens and seller ledger details stay
        server-side; PDFs are exposed only through the owner-scoped download.
        """
        from demo_finance import FinanceDocument, FinanceDocumentPayload, FinanceLedgerEntry

        attempts = (db.query(StripeCheckoutAttempt).filter(
            StripeCheckoutAttempt.guest_id == guest.id,
            StripeCheckoutAttempt.status.in_(("paid", "refunded", "needs_review")),
        ).order_by(StripeCheckoutAttempt.created_at.desc(),
                   StripeCheckoutAttempt.attempt_id.desc())
         .offset(offset).limit(limit + 1).all())
        has_more = len(attempts) > limit
        attempts = attempts[:limit]
        if not attempts:
            return {"payments": [], "has_more": False, "next_offset": None,
                    "notice": "Payment confirmations are not tax invoices."}

        by_id = {row.attempt_id: row for row in attempts}
        ledger = db.query(FinanceLedgerEntry).filter(
            FinanceLedgerEntry.order_reference.in_(by_id),
            FinanceLedgerEntry.source == "stripe",
            FinanceLedgerEntry.category.in_(("sale", "refund")),
        ).order_by(FinanceLedgerEntry.occurred_at.asc(), FinanceLedgerEntry.id.asc()).all()
        sales = {}
        refunds = {key: [] for key in by_id}
        for entry in ledger:
            row = by_id.get(entry.order_reference)
            if (row is None or entry.owner_account_id != row.owner_account_id or
                    entry.event_id != row.event_id or entry.currency != row.currency):
                continue
            if (entry.category == "sale" and entry.amount_minor == row.amount_minor and
                    entry.source_key == "session:" + (row.session_id or "")):
                sales[row.attempt_id] = entry
            elif entry.category == "refund" and entry.amount_minor < 0 and \
                    entry.source_key.startswith("charge:"):
                refunds[row.attempt_id].append(entry)

        doc_keys = {"stripe-sale:" + key for key in by_id}
        doc_keys.update("stripe-refund:" + entry.source_key
                        for entries in refunds.values() for entry in entries)
        documents = (db.query(FinanceDocument, FinanceDocumentPayload.source_key)
                     .join(FinanceDocumentPayload,
                           FinanceDocumentPayload.document_id == FinanceDocument.id)
                     .filter(FinanceDocumentPayload.source_key.in_(doc_keys),
                             FinanceDocument.owner_account_id.in_(
                                 {row.owner_account_id for row in attempts}),
                             FinanceDocumentPayload.owner_account_id ==
                                 FinanceDocument.owner_account_id).all())
        document_by_key = {(document.owner_account_id, source): document
                           for document, source in documents}
        titles = {event.id: event.title for event in db.query(main.Event).filter(
            main.Event.id.in_({row.event_id for row in attempts})).all()}

        results = []
        for row in attempts:
            sale = sales.get(row.attempt_id)
            if sale is None:
                # Never label a payment successful without a provider ledger sale.
                continue
            refund_items = refunds[row.attempt_id]
            refunded_minor = min(row.amount_minor,
                                 sum(-entry.amount_minor for entry in refund_items))
            state = ("needs_review" if row.status == "needs_review" else
                     "refunded" if refunded_minor >= row.amount_minor else
                     "partially_refunded" if refunded_minor else
                     "paid")
            payment_document = document_by_key.get(
                (row.owner_account_id, "stripe-sale:" + row.attempt_id))
            items = []
            for entry in refund_items:
                doc = document_by_key.get(
                    (row.owner_account_id, "stripe-refund:" + entry.source_key))
                items.append({"amount_minor": -entry.amount_minor,
                              "occurred_at": aware(entry.occurred_at).isoformat(),
                              "document": ({"id": doc.id, "number": doc.document_number}
                                           if doc and doc.kind == "refund_confirmation" else None)})
            results.append({
                "id": row.attempt_id, "event_id": row.event_id,
                "event_title": titles.get(row.event_id) or f"Event #{row.event_id}",
                "status": state, "amount_minor": row.amount_minor,
                "refunded_minor": refunded_minor, "currency": row.currency,
                "paid_at": aware(row.paid_at or sale.occurred_at).isoformat(),
                "payment_document": ({"id": payment_document.id,
                                      "number": payment_document.document_number}
                                     if payment_document and
                                     payment_document.kind == "payment_confirmation" else None),
                "refunds": items,
                "purchase_terms_available": bool(row.buyer_terms_snapshot_json),
            })
        return {"payments": results, "has_more": has_more,
                "next_offset": offset + limit if has_more else None,
                "notice": "Payment confirmations are not tax invoices."}

    @app.get("/demo/me/payments/{attempt_id}/documents/{document_id}")
    def buyer_payment_document(attempt_id: str, document_id: int,
                               guest=Depends(guest_for), db: Session = Depends(get_db)):
        """Return immutable PDF evidence only to the buyer of this exact sale."""
        from demo_finance import FinanceDocument, FinanceDocumentPayload, FinanceLedgerEntry
        from demo_finance_documents import verified_document_bytes

        attempt = db.query(StripeCheckoutAttempt).filter(
            StripeCheckoutAttempt.attempt_id == attempt_id,
            StripeCheckoutAttempt.guest_id == guest.id,
            StripeCheckoutAttempt.status.in_(("paid", "refunded", "needs_review")),
        ).first()
        if attempt is None:
            raise HTTPException(404, "payment_document_not_found")
        refund_sources = db.query(FinanceLedgerEntry.source_key).filter(
            FinanceLedgerEntry.order_reference == attempt_id,
            FinanceLedgerEntry.owner_account_id == attempt.owner_account_id,
            FinanceLedgerEntry.event_id == attempt.event_id,
            FinanceLedgerEntry.currency == attempt.currency,
            FinanceLedgerEntry.source == "stripe",
            FinanceLedgerEntry.category == "refund",
            FinanceLedgerEntry.amount_minor < 0,
        ).all()
        allowed_keys = {"stripe-sale:" + attempt_id}
        allowed_keys.update("stripe-refund:" + source for (source,) in refund_sources
                            if source.startswith("charge:"))
        document = (db.query(FinanceDocument).join(
            FinanceDocumentPayload,
            FinanceDocumentPayload.document_id == FinanceDocument.id).filter(
                FinanceDocument.id == document_id,
                FinanceDocument.owner_account_id == attempt.owner_account_id,
                FinanceDocumentPayload.owner_account_id == attempt.owner_account_id,
                FinanceDocumentPayload.source_key.in_(allowed_keys),
                FinanceDocument.kind.in_(("payment_confirmation", "refund_confirmation")),
            ).first())
        if document is None:
            raise HTTPException(404, "payment_document_not_found")
        try:
            pdf = verified_document_bytes(db, document)
        except ValueError:
            raise HTTPException(409, "payment_document_integrity_failure") from None
        return Response(content=pdf, media_type="application/pdf", headers={
            "Content-Disposition": f'attachment; filename="{document.document_number}.pdf"',
            "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})

    @app.get("/demo/me/payments/{attempt_id}/purchase-terms")
    def buyer_purchase_terms(attempt_id: str, response: Response, guest=Depends(guest_for), db: Session=Depends(get_db)):
        from demo_buyer_terms import copy_text
        from demo_finance import FinanceLedgerEntry
        row=db.query(StripeCheckoutAttempt).filter_by(attempt_id=attempt_id,guest_id=guest.id).first()
        if not row or row.status not in {"paid","refunded","needs_review"}:
            raise HTTPException(404,"purchase_terms_not_found")
        if not db.query(FinanceLedgerEntry.id).filter_by(owner_account_id=row.owner_account_id,category="sale",order_reference=row.attempt_id).first():
            raise HTTPException(404,"purchase_terms_not_found")
        content=copy_text(row)
        if not content:
            raise HTTPException(404,"purchase_terms_not_found")
        response.headers["Cache-Control"]="private, no-store"
        return {"text":content}

    @app.get("/demo/me/events/{event_id}/stripe-checkout")
    def status(event_id: int, response: Response,
               x_event_invite: str | None = Header(default=None),
               guest=Depends(guest_for), db: Session = Depends(get_db)):
        response.headers["Cache-Control"] = "private, no-store"
        if _config_mode() == "live":
            from demo_auth_security import guard_rate, record_rate
            guard_rate(db,"stripe_status",str(guest.id),30,60)
            record_rate(db,"stripe_status",str(guest.id),60)
        row = (db.query(StripeCheckoutAttempt).filter(
            StripeCheckoutAttempt.event_id == event_id,
            StripeCheckoutAttempt.guest_id == guest.id,
        ).order_by(StripeCheckoutAttempt.created_at.desc()).first())
        data = public_status(row)
        from demo_publication import require_published
        from demo_event_access import require_invite
        try:
            require_published(db,event_id)
            require_invite(db,event_id,x_event_invite)
        except HTTPException:
            if row is None:
                raise
            # Existing buyer can still see their own order, but cannot query
            # private seller details or reopen an inaccessible event.
            data["available"] = False
            return data
        available, reason = _checkout_readiness(db, event_id)
        data["available"] = available
        if available and _config_mode() == "live":
            pilot = pilot_config()
            if pilot is not None:
                data["seller"] = {"legal_name": pilot.legal_name, "ico": pilot.ico,
                                  "address": pilot.address, "claims_email": pilot.claims_email}

        from demo_buyer_terms import required as terms_required
        if data["available"] and terms_required(_config_mode()):
            offer=_buyer_offer(db,main,db.get(main.Event,event_id),guest)
            if not offer:
                data["available"]=False
                reason="buyer_terms_or_verified_email_required"
            else:
                data["purchase_offer"]=offer
        from demo_qa_access import qa_relaxed_auth
        if qa_relaxed_auth():
            data["unavailable_reason"] = reason
            if reason:
                LOG.info("qa_checkout_unavailable event=%s reason=%s", event_id, reason)
        return data

    @app.get("/demo/me/events/{event_id}/payment-confirmation")
    def buyer_payment_confirmation(event_id: int, guest=Depends(guest_for),
                                   db: Session = Depends(get_db)):
        """Only the authenticated purchaser may retrieve this payment evidence."""
        from demo_finance import FinanceDocument, FinanceDocumentPayload
        from demo_finance_documents import verified_document_bytes
        attempt = db.query(StripeCheckoutAttempt).filter(
            StripeCheckoutAttempt.event_id == event_id,
            StripeCheckoutAttempt.guest_id == guest.id,
            StripeCheckoutAttempt.status.in_(("paid", "refunded", "needs_review")),
        ).order_by(StripeCheckoutAttempt.created_at.desc()).first()
        if attempt is None:
            raise HTTPException(404, "payment_confirmation_not_found")
        document = db.query(FinanceDocument).join(
            FinanceDocumentPayload, FinanceDocumentPayload.document_id == FinanceDocument.id).filter(
            FinanceDocument.owner_account_id == attempt.owner_account_id,
            FinanceDocumentPayload.source_key == "stripe-sale:" + attempt.attempt_id).first()
        if document is None:
            raise HTTPException(404, "payment_confirmation_not_available")
        try:
            pdf = verified_document_bytes(db, document)
        except ValueError:
            raise HTTPException(409, "payment_confirmation_integrity_failure") from None
        return Response(content=pdf, media_type="application/pdf", headers={
            "Content-Disposition": f'attachment; filename="{document.document_number}.pdf"',
            "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})

    @app.post("/demo/me/events/{event_id}/stripe-checkout", status_code=201)
    def checkout(event_id: int, payload: CheckoutRequest, response: Response,
                 x_event_invite: str | None = Header(default=None),
                 guest=Depends(guest_for), db: Session = Depends(get_db)):
        from demo_event_access import require_invite
        from demo_publication import require_published
        from demo_pilot_ops import booking_cutoff_reached
        from demo_roles import EventOwnership
        from demo_finance import OrganizerFinanceProfile

        response.headers["Cache-Control"] = "private, no-store"
        response.headers["Pragma"] = "no-cache"
        if _config_mode() == "disabled":
            raise HTTPException(409, "stripe_checkout_disabled")
        if _config_mode() == "live":
            from demo_auth_security import guard_rate, record_rate
            guard_rate(db,"stripe_checkout",str(guest.id),6,300)
            record_rate(db,"stripe_checkout",str(guest.id),300)
        event = db.query(main.Event).filter(main.Event.id == event_id).with_for_update().first()
        if event is None:
            raise HTTPException(404, "event_not_found")
        require_published(db, event_id)
        require_invite(db, event_id, x_event_invite)
        if (event.is_cancelled or event.starts_at is None or main.event_has_started(event)
                or booking_cutoff_reached(db, event)):
            raise HTTPException(409, "event_registration_closed")
        # Do not offer a payment that cannot finish before the event starts.
        now = utcnow()
        starts = main.normalize_event_datetime(event.starts_at).astimezone(timezone.utc)
        if starts <= now + timedelta(minutes=HOLD_MINUTES + 2):
            raise HTTPException(409, "checkout_too_close_to_start")
        if main.price_decimal(event.price) <= 0:
            raise HTTPException(409, "free_checkout_required")
        try:
            minor = exact_minor_units(event.price, event.currency)
        except StripeSandboxError:
            raise HTTPException(409, "invalid_event_price") from None
        owner = db.get(EventOwnership, event_id)
        profile = (db.query(OrganizerFinanceProfile).filter(
            OrganizerFinanceProfile.owner_account_id == owner.owner_account_id).with_for_update().first()
            if owner else None)
        if profile is None or not _checkout_available(db, event_id):
            raise HTTPException(409, "organizer_stripe_unavailable")
        if db.query(main.DemoTicket).filter(main.DemoTicket.event_id == event_id,
                                            main.DemoTicket.guest_id == guest.id,
                                            main.DemoTicket.ticket_status == "active").first():
            raise HTTPException(409, "already_registered")
        if main.telegram_guest_has_bot_registration(db, guest, event_id):
            raise HTTPException(409, "already_registered_via_bot")
        # One live attempt per guest/event. A second call reuses the same
        # idempotency key; it cannot create a new charge for an existing hold.
        expire_event_holds(db, event_id)
        row = db.query(StripeCheckoutAttempt).filter(
            StripeCheckoutAttempt.event_id == event_id,
            StripeCheckoutAttempt.guest_id == guest.id,
            StripeCheckoutAttempt.status.in_(("creating", "open", "paid", "needs_review")),
        ).order_by(StripeCheckoutAttempt.created_at.desc()).first()
        if row and row.status in {"paid", "needs_review"}:
            raise HTTPException(409, "payment_already_processed")
        if row and (row.amount_minor != minor or row.currency != event.currency or
                    row.connected_account != profile.stripe_account_id):
            # An event was edited while a Checkout Session was held. Keeping
            # the previous immutable price avoids a client-facing bait/switch.
            raise HTTPException(409, "checkout_price_or_seller_changed")
        if _config_mode() == "live":
            pilot = pilot_config()
            # Event row is locked above; all attempts count regardless of
            # payment/refund/expiry state. Existing sessions do not consume
            # another unit, but cannot bypass a pause or price/currency cap.
            if (not pilot_scope(pilot, event_id=event_id, owner_id=owner.owner_account_id,
                                account=profile.stripe_account_id, ico=profile.ico,
                                legal_name=profile.legal_name, now=utcnow())
                    or event.currency != "CZK" or not 50 <= minor <= pilot.max_ticket_minor):
                raise HTTPException(409, "pilot_sales_unavailable")
            if row is None:
                count, committed = db.query(func.count(StripeCheckoutAttempt.attempt_id),
                    func.coalesce(func.sum(StripeCheckoutAttempt.amount_minor), 0)).filter(
                    StripeCheckoutAttempt.event_id == event_id).one()
                if not pilot_budget(pilot, amount_minor=minor, currency=event.currency,
                                    attempts=int(count), committed_minor=int(committed)):
                    raise HTTPException(409, "pilot_budget_exhausted")
        from demo_buyer_terms import required as terms_required, accepted_snapshot, verified_buyer_email, parse_snapshot
        buyer_snapshot=None
        if terms_required(_config_mode()):
            offer=_buyer_offer(db,main,event,guest)
            email=verified_buyer_email(db,guest)
            if not offer or not email or not payload.confirm_purchase_terms or payload.terms_quote_sha256 != offer["quote_sha256"]:
                raise HTTPException(409,"buyer_terms_confirmation_required")
            if row is not None:
                saved=parse_snapshot(row)
                if not saved or saved["offer"]["quote_sha256"] != offer["quote_sha256"]:
                    raise HTTPException(409,"checkout_terms_changed")
            else:
                buyer_snapshot=accepted_snapshot(offer,payload.language,email,now)
        if row is None:
            from demo_waitlist_offers import offer_count
            active = main.get_registered_count(db, event_id)
            if (event.max_participants is not None and
                    active + offer_count(db, event_id, guest_id=guest.id) >= event.max_participants):
                raise HTTPException(409, "event_full")
            row = StripeCheckoutAttempt(
                attempt_id=secrets.token_hex(16), event_id=event_id,
                guest_id=guest.id, owner_account_id=owner.owner_account_id,
                connected_account=profile.stripe_account_id,
                amount_minor=minor, currency=event.currency,
                seller_snapshot_json=json.dumps({"legal_name":profile.legal_name,"ico":profile.ico,
                    "dic":profile.dic,"vat_status":profile.vat_status},sort_keys=True),
                buyer_terms_snapshot_json=buyer_snapshot,
                status="creating", source=payload.source,
                language=payload.language, created_at=now,
                expires_at=now + timedelta(minutes=HOLD_MINUTES),
            )
            db.add(row)
        elif row.status == "open" and row.session_id:
            if aware(row.expires_at) > utcnow():
                try:
                    if not account_ready(row.connected_account):
                        raise StripeSandboxError("connected_account_not_ready")
                    session = retrieve_session(_expected(row))
                    if session.get("id") != row.session_id:
                        raise StripeSandboxError("checkout_session_mismatch")
                    reused = embedded_session(session, row.connected_account)
                except StripeSandboxError:
                    raise HTTPException(503, "stripe_checkout_not_available") from None
                return {"status": "open", **{key: reused[key] for key in
                        ("client_secret", "connected_account", "publishable_key")},
                        "expires_at": aware(row.expires_at).isoformat()}
        db.commit()

        # Outside transaction; payment provider network time is not held under
        # a database lock. Existing attempts remain reserved on timeouts.
        try:
            if not account_ready(row.connected_account):
                raise StripeSandboxError("connected_account_not_ready")
            if _config_mode() == "live" and not payout_destination_ready(row.connected_account):
                raise StripeSandboxError("pilot_payout_destination_unverified")
            result = create_session(_expected(row), title=event.title,
                                    web_origin=os.getenv("STRIPE_PUBLIC_WEB_ORIGIN", ""),
                                    expires_at=int(aware(row.expires_at).timestamp()))
        except StripeSandboxError as error:
            LOG.warning("checkout_not_created event=%s reason=%s", event_id, error)
            raise HTTPException(503, "stripe_checkout_not_available") from None
        # A signed webhook can complete while the browser request is in flight.
        db.query(main.Event).filter(main.Event.id == event_id).with_for_update().first()
        db.refresh(row)
        if row.session_id and row.session_id != result["id"]:
            raise HTTPException(409, "checkout_session_conflict")
        if row.status in {"creating", "open"}:
            row.session_id = result["id"]
            # Never persist the Checkout client_secret. It can be retrieved
            # from Stripe only for this authenticated buyer's existing hold.
            row.status = "open"
            db.commit()
        if _config_mode() == "live" and not _checkout_available(db,event_id):
            # A security event may have arrived while Stripe was creating the session.
            # Keep its reference for reconciliation, but never hand out its secret.
            raise HTTPException(409,"pilot_sales_unavailable")
        return {"status": row.status,
                **{key: result[key] for key in ("client_secret", "connected_account", "publishable_key")},
                "expires_at": aware(row.expires_at).isoformat()}

    @app.post("/demo/stripe/connect/webhook", status_code=200)
    async def webhook(request: Request, response: Response, db: Session = Depends(get_db)):
        # Never authenticate Stripe webhooks via browser/guest session.
        if _config_mode() == "disabled":
            raise HTTPException(404, "not_found")
        # Bound the actual streamed bytes before allocating the body buffer.
        raw = bytearray()
        async for chunk in request.stream():
            if len(raw) + len(chunk) > 128 * 1024:
                raise HTTPException(413, "stripe_webhook_too_large")
            raw.extend(chunk)
        raw = bytes(raw)
        try:
            signed = signed_event(raw, request.headers.get("stripe-signature", ""))
        except StripeSandboxError:
            raise HTTPException(400, "invalid_stripe_signature") from None
        response.headers["Cache-Control"] = "no-store"
        event_type = signed.get("type")
        if event_type in {"account.external_account.created", "account.external_account.updated",
                          "account.external_account.deleted", "account.application.deauthorized"}:
            # Signed provider security events can revoke, but never grant,
            # local approval. Keep refund and payment reconciliation available.
            webhook_mode = _config_mode()
            if webhook_mode == "live":
                if signed["account"] != os.getenv("STRIPE_PILOT_CONNECTED_ACCOUNT"):
                    return {"received": True, "ignored": True}
                expected_owner = os.getenv("STRIPE_PILOT_OWNER_ID")
            else:
                qa_owner = _qa_security_hold_owner(db)
                if qa_owner is None:
                    return {"received": True, "ignored": True}
                expected_owner = str(qa_owner)
            from demo_finance import OrganizerFinanceProfile
            profile = db.query(OrganizerFinanceProfile).filter(
                OrganizerFinanceProfile.stripe_account_id == signed["account"]).with_for_update().first()
            if profile is None or str(profile.owner_account_id) != expected_owner:
                return {"received": True, "ignored": True}
            if db.get(StripeSellerSecurityEvent, signed["id"]):
                return {"received": True, "duplicate": True}
            profile.verified_at = None
            profile.verified_payout_sha256 = None
            profile.charges_enabled = False
            profile.payouts_enabled = False
            db.add(StripeSellerSecurityEvent(stripe_event_id=signed["id"],
                       owner_account_id=profile.owner_account_id,event_type=event_type))
            db.commit()
            LOG.error("stripe_pilot_seller_security_hold event_type=%s",event_type)
            if webhook_mode == "live" and db.get_bind().dialect.name == "postgresql":
                from db.session import SessionLocal
                from demo_security_alerts import record_in_separate_transaction
                record_in_separate_transaction(SessionLocal,"stripe_seller_hold",
                    profile.owner_account_id,"Stripe security hold",
                    getattr(request.state,"incident_request_id",None) or secrets.token_hex(16))
            return {"received": True, "seller_review_required": True}
        if event_type == "charge.refunded":
            return _process_refund(db, main, signed)
        if event_type in {"charge.dispute.created", "charge.dispute.updated", "charge.dispute.closed"}:
            return _process_dispute(db, main, signed)
        if event_type not in {"checkout.session.completed", "checkout.session.async_payment_succeeded"}:
            # Explicitly ignore; other types need separately reviewed refund/
            # dispute accounting and must not silently change ticket status.
            return {"received": True, "ignored": True}
        obj = (signed.get("data") or {}).get("object")
        if not isinstance(obj, dict):
            raise HTTPException(400, "invalid_checkout_event")
        attempt_id, session_id = obj.get("client_reference_id"), obj.get("id")
        if (not isinstance(attempt_id, str) or len(attempt_id) != 32 or
                not isinstance(session_id, str)):
            raise HTTPException(400, "invalid_checkout_event")
        row = db.get(StripeCheckoutAttempt, attempt_id)
        if row is None or row.connected_account != signed["account"]:
            # A Connect account may belong to other services/events. A signed
            # but unknown payment is never attached to a guessed reservation.
            raise HTTPException(400, "unknown_checkout_attempt")
        if db.get(StripeWebhookReceipt, signed["id"]):
            return {"received": True, "duplicate": True}
        if not row.session_id:
            # Never let a provider event attach a different session to an
            # unbound local attempt. Stripe retries after creation commits.
            raise HTTPException(409, "checkout_session_not_bound")
        if row.session_id != session_id:
            raise HTTPException(400, "checkout_session_mismatch")
        expected = _expected(row, session_id)
        try:
            session = retrieve_session(expected)
            validate_paid_session(signed, session, expected, livemode=mode() == "live")
        except StripeSandboxError as error:
            LOG.warning("stripe_reconcile_failed attempt=%s reason=%s", attempt_id, error)
            # Stripe retries; no QR, ledger, or ack for unverifiable evidence.
            raise HTTPException(400, "checkout_not_verified") from None
        event = db.query(main.Event).filter(main.Event.id == row.event_id).with_for_update().first()
        db.refresh(row)
        if db.get(StripeWebhookReceipt, signed["id"]):
            return {"received": True, "duplicate": True}
        if not row.session_id:
            # Never let a provider event attach a different session to an
            # unbound local attempt. Stripe retries after creation commits.
            raise HTTPException(409, "checkout_session_not_bound")
        if row.session_id != session_id:
            raise HTTPException(400, "checkout_session_mismatch")
        row.session_id = session_id
        row.payment_intent_id = session["payment_intent"]
        if row.status not in {"paid", "refunded", "needs_review"}:
            from demo_finance import FinanceLedgerEntry
            if not db.query(FinanceLedgerEntry.id).filter(
                FinanceLedgerEntry.source == "stripe",
                FinanceLedgerEntry.source_key == "session:" + session_id,
            ).first():
                recorded_at = utcnow()
                db.add(FinanceLedgerEntry(
                    owner_account_id=row.owner_account_id, event_id=row.event_id,
                    category="sale", amount_minor=row.amount_minor,
                    currency=row.currency, source="stripe",
                    source_key="session:" + session_id,
                    order_reference=row.attempt_id, verified_tax_minor=None,
                    occurred_at=recorded_at,
                ))
                from demo_finance_documents import record_transaction_document
                document = record_transaction_document(
                    db, owner=row.owner_account_id, kind="payment_confirmation",
                    source_key=row.attempt_id, attempt_id=row.attempt_id,
                    event_title=event.title if event else f"Event #{row.event_id}",
                    amount_minor=row.amount_minor, currency=row.currency,
                    occurred_at=recorded_at, test_mode=mode() == "test")
                if document is None:
                    LOG.warning("stripe_payment_document_missing_verified_issuer attempt=%s", row.attempt_id)
            existing = db.query(main.DemoTicket).filter(
                main.DemoTicket.event_id == row.event_id,
                main.DemoTicket.guest_id == row.guest_id,
            ).first()
            from demo_roles import EventOwnership
            current_owner = db.get(EventOwnership, row.event_id)
            try:
                unchanged_price = bool(event and event.currency == row.currency and
                                       exact_minor_units(event.price, event.currency) == row.amount_minor)
            except StripeSandboxError:
                unchanged_price = False
            occupying = row.status in {"creating", "open"} and aware(row.expires_at) > utcnow()
            already_full = (event is None or event.max_participants is not None and
                            main.get_registered_count(db, row.event_id) - int(occupying) >= event.max_participants)
            from demo_buyer_terms import parse_snapshot, event_snapshot
            saved_terms=parse_snapshot(row)
            material_change=bool(saved_terms and event and (not event.starts_at or saved_terms["offer"]["event"] != event_snapshot(event,main.normalize_event_datetime(event.starts_at))))
            missing_live_terms=mode()=="live" and not saved_terms
            reason = ("event_unavailable" if not event or event.is_cancelled or main.event_has_started(event)
                      else "hold_expired" if not occupying
                      else "seller_changed" if not current_owner or current_owner.owner_account_id != row.owner_account_id
                      else "purchase_terms_missing" if missing_live_terms
                      else "event_terms_changed" if material_change
                      else "price_changed" if not unchanged_price
                      else "existing_ticket" if existing and existing.ticket_status == "active"
                      else "event_full" if already_full else "")
            if reason:
                # Money was *actually* collected. Keep immutable sale evidence;
                # never issue a ticket or claim an automatic refund occurred.
                row.status = "needs_review"
                row.review_reason = reason
                LOG.error("stripe_paid_needs_review attempt=%s reason=%s", attempt_id, reason)
            else:
                from demo_email import queue_email, queue_event_reminder
                ticket = existing or main.DemoTicket(
                    event_id=row.event_id, guest_id=row.guest_id,
                    qr_token=secrets.token_urlsafe(32))
                if existing is None:
                    db.add(ticket)
                else:
                    ticket.qr_token = secrets.token_urlsafe(32)
                ticket.ticket_status = "active"
                ticket.payment_status = "paid"
                ticket.payment_provider = "stripe_connect"
                ticket.stripe_attempt_id = row.attempt_id
                ticket.payment_amount = str(Decimal(row.amount_minor) / 100)
                ticket.currency = row.currency
                ticket.checked_in_at = None
                ticket.cancelled_at = None
                ticket.acquisition_source = row.source
                db.flush()
                guest = db.get(main.DemoGuest, row.guest_id)
                queue_email(db, kind="ticket",
                            event_key=f"ticket:{ticket.id}:issue:{hashlib.sha256(ticket.qr_token.encode()).hexdigest()[:20]}",
                            recipient=guest.email if guest else None,
                            guest_id=row.guest_id, ticket_id=ticket.id, language=row.language)
                if guest:
                    queue_event_reminder(db, event=event, guest=guest, ticket=ticket,
                                         language=row.language)
                row.status = "paid"
                row.paid_at = utcnow()
        from demo_buyer_terms import queue_copy
        queue_copy(db,row,db.get(main.DemoGuest,row.guest_id))
        db.add(StripeWebhookReceipt(stripe_event_id=signed["id"],
                                    attempt_id=row.attempt_id, event_type=event_type))
        db.commit()
        return {"received": True}
