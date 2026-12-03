"""Server-owned Stripe Checkout holds, receipts and operator review state.

The ticket and immutable finance ledger are written only by a webhook handler
after independently retrieving a paid Session under the exact Connect account.
"""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import (BigInteger, CheckConstraint, Column, DateTime, ForeignKey,
                        Integer, String, Text, UniqueConstraint, func)
from db.base import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def aware(value: datetime) -> datetime:
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


class StripeCheckoutAttempt(Base):
    __tablename__ = "tt_stripe_checkout_attempts"
    attempt_id = Column(String(32), primary_key=True)
    event_id = Column(Integer, ForeignKey("events.id"), nullable=False, index=True)
    guest_id = Column(Integer, ForeignKey("demo_guests.id"), nullable=False, index=True)
    owner_account_id = Column(Integer, ForeignKey("demo_web_accounts.id"), nullable=False)
    connected_account = Column(String(100), nullable=False)
    amount_minor = Column(BigInteger, nullable=False)
    currency = Column(String(3), nullable=False)
    status = Column(String(20), nullable=False, default="creating")
    session_id = Column(String(200), nullable=True, unique=True)
    payment_intent_id = Column(String(200), nullable=True, unique=True)
    checkout_url = Column(Text, nullable=True)
    seller_snapshot_json = Column(Text, nullable=True)
    buyer_terms_snapshot_json = Column(Text, nullable=True)
    source = Column(String(40), nullable=False, default="direct")
    language = Column(String(2), nullable=False, default="en")
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    paid_at = Column(DateTime(timezone=True), nullable=True)
    review_reason = Column(String(60), nullable=True)
    __table_args__ = (
        CheckConstraint("status IN ('creating','open','paid','refunded','expired','failed','needs_review')", name="ck_stripe_attempt_status"),
        CheckConstraint("currency IN ('CZK','EUR')", name="ck_stripe_attempt_currency"),
        CheckConstraint("amount_minor >= 50", name="ck_stripe_attempt_minimum"),
        CheckConstraint("expires_at > created_at", name="ck_stripe_attempt_expiry"),
    )


class StripeWebhookReceipt(Base):
    __tablename__ = "tt_stripe_webhook_receipts"
    stripe_event_id = Column(String(200), primary_key=True)
    attempt_id = Column(String(32), ForeignKey("tt_stripe_checkout_attempts.attempt_id"), nullable=False)
    event_type = Column(String(90), nullable=False)
    processed_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)


def active_hold_count(db, event_id: int) -> int:
    return int(db.query(func.count(StripeCheckoutAttempt.attempt_id)).filter(
        StripeCheckoutAttempt.event_id == event_id,
        StripeCheckoutAttempt.status.in_(("creating", "open")),
        StripeCheckoutAttempt.expires_at > utcnow(),
    ).scalar() or 0)


def expire_event_holds(db, event_id: int) -> None:
    for row in db.query(StripeCheckoutAttempt).filter(
        StripeCheckoutAttempt.event_id == event_id,
        StripeCheckoutAttempt.status.in_(("creating", "open")),
        StripeCheckoutAttempt.expires_at <= utcnow(),
    ).all():
        row.status = "expired"


def public_status(row: StripeCheckoutAttempt | None) -> dict:
    if row is None:
        return {"status": "not_started", "expires_at": None, "ticket_id": None}
    return {"status": row.status,
            "expires_at": aware(row.expires_at).isoformat(),
            # Never return a session URL in GET: it is a payment bearer link.
            "ticket_id": None}


def flag_cancelled_paid_ticket(db, ticket) -> None:
    """Cancellation ends admission, never asserts a refund without Stripe evidence."""
    attempt_id = getattr(ticket, "stripe_attempt_id", None)
    if not attempt_id:
        return
    row = db.query(StripeCheckoutAttempt).filter(
        StripeCheckoutAttempt.attempt_id == attempt_id,
        StripeCheckoutAttempt.event_id == ticket.event_id,
        StripeCheckoutAttempt.guest_id == ticket.guest_id,
    ).with_for_update().first()
    if row is not None and row.status == "paid":
        row.status = "needs_review"
        row.review_reason = "ticket_cancelled_refund_review"


class StripeSellerSecurityEvent(Base):
    """Deduplicated provider security signals; no raw banking information."""
    __tablename__ = "tt_stripe_seller_security_events"
    stripe_event_id = Column(String(200), primary_key=True)
    owner_account_id = Column(Integer, ForeignKey("demo_web_accounts.id"), nullable=False)
    event_type = Column(String(90), nullable=False)
    processed_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
