"""Fail-closed, single-event initial LIVE pilot. Never gates payment webhooks.

All values are deployment-time approved by the operator. No names/slugs are
used for authorization. The lifetime attempt budget deliberately includes
expired, failed and refunded attempts, preventing reuse of exposure budget.
"""
from dataclasses import dataclass
from datetime import datetime, timezone
import os
import re
from typing import Mapping


@dataclass(frozen=True)
class Pilot:
    event_id: int
    owner_id: int
    account: str
    ico: str
    legal_name: str
    address: str
    claims_email: str
    max_ticket_minor: int
    max_attempts: int
    max_total_minor: int
    closes_at: datetime


def config(env: Mapping[str, str] | None = None) -> Pilot | None:
    e = os.environ if env is None else env
    if e.get("STRIPE_PILOT_NEW_SALES") != "YES":
        return None
    def integer(key, maximum):
        raw = e.get(key, "")
        if not re.fullmatch(r"[1-9][0-9]{0,15}", raw):
            raise ValueError(key)
        value = int(raw)
        if value > maximum:
            raise ValueError(key)
        return value
    try:
        account = e.get("STRIPE_PILOT_CONNECTED_ACCOUNT", "")
        ico = e.get("STRIPE_PILOT_SELLER_ICO", "")
        name = e.get("STRIPE_PILOT_SELLER_NAME", "").strip()
        address = e.get("STRIPE_PILOT_SELLER_ADDRESS", "").strip()
        email = e.get("STRIPE_PILOT_CLAIMS_EMAIL", "").strip()
        if (not re.fullmatch(r"acct_[A-Za-z0-9]{8,64}", account)
                or not re.fullmatch(r"[0-9]{8}", ico)
                or not 2 <= len(name) <= 255 or not 5 <= len(address) <= 500
                or len(email) > 254 or not re.fullmatch(r"[^\s@<>]+@[^\s@<>]+\.[^\s@<>]+", email)):
            return None
        closes = datetime.fromisoformat(e.get("STRIPE_PILOT_CLOSES_AT", "").replace("Z", "+00:00"))
        if closes.tzinfo is None:
            return None
        p = Pilot(integer("STRIPE_PILOT_EVENT_ID", 2**31-1),
                  integer("STRIPE_PILOT_OWNER_ID", 2**31-1),
                  account, ico, name, address, email,
                  integer("STRIPE_PILOT_MAX_TICKET_MINOR", 100_000_000),
                  integer("STRIPE_PILOT_MAX_ATTEMPTS", 1000),
                  integer("STRIPE_PILOT_MAX_TOTAL_MINOR", 100_000_000),
                  closes.astimezone(timezone.utc))
        return p if 50 <= p.max_ticket_minor <= p.max_total_minor else None
    except (ValueError, TypeError, OverflowError):
        return None


def scope(p: Pilot | None, *, event_id: int, owner_id: int, account: str,
          ico: str, legal_name: str, now: datetime) -> bool:
    return bool(p and now.tzinfo is not None and now < p.closes_at
                and (event_id, owner_id, account, ico, legal_name) ==
                (p.event_id, p.owner_id, p.account, p.ico, p.legal_name))


def budget(p: Pilot, *, amount_minor: int, currency: str,
           attempts: int, committed_minor: int) -> bool:
    return (currency == "CZK" and type(amount_minor) is int
            and 50 <= amount_minor <= p.max_ticket_minor
            and type(attempts) is int and 0 <= attempts < p.max_attempts
            and type(committed_minor) is int and 0 <= committed_minor
            and committed_minor + amount_minor <= p.max_total_minor)


def onboarding_allowed(owner_id: int, ico: str, legal_name: str,
                       env: Mapping[str, str] | None = None) -> bool:
    """Independent, explicit live onboarding approval; no sales switch needed."""
    e = os.environ if env is None else env
    owner = e.get("STRIPE_PILOT_OWNER_ID", "")
    return bool(e.get("STRIPE_PILOT_ONBOARDING") == "YES"
                and type(owner_id) is int and owner_id > 0 and owner == str(owner_id)
                and isinstance(ico, str) and re.fullmatch(r"[0-9]{8}", ico)
                and ico == e.get("STRIPE_PILOT_SELLER_ICO")
                and isinstance(legal_name, str) and 2 <= len(legal_name) <= 255
                and legal_name == e.get("STRIPE_PILOT_SELLER_NAME"))


def merchant_access_allowed(owner_id: int, ico: str, legal_name: str,
                            account: str, env: Mapping[str, str] | None = None) -> bool:
    """Permit only the pinned seller; preserve finance access after sales stop."""
    e = os.environ if env is None else env
    return bool(type(owner_id) is int and owner_id > 0
                and str(owner_id) == e.get("STRIPE_PILOT_OWNER_ID")
                and isinstance(ico, str) and re.fullmatch(r"[0-9]{8}", ico)
                and ico == e.get("STRIPE_PILOT_SELLER_ICO")
                and isinstance(legal_name, str) and 2 <= len(legal_name) <= 255
                and legal_name == e.get("STRIPE_PILOT_SELLER_NAME")
                and isinstance(account, str) and re.fullmatch(r"acct_[A-Za-z0-9]{8,64}", account)
                and (account == e.get("STRIPE_PILOT_CONNECTED_ACCOUNT")
                     or (not e.get("STRIPE_PILOT_CONNECTED_ACCOUNT")
                         and onboarding_allowed(owner_id, ico, legal_name, e))))


def requires_stripe(event_id: int, db=None) -> bool:
    """A selected pilot event stays Stripe-only even when new sales are paused."""
    if type(event_id) is not int or event_id <= 0:
        return False
    if str(event_id) == os.getenv("STRIPE_PILOT_EVENT_ID", ""):
        return True
    # In the isolated QA environment every priced event uses the payment path.
    from demo_qa_access import qa_relaxed_auth
    if qa_relaxed_auth():
        return True
    if db is not None:
        from demo_stripe_payments import StripeCheckoutAttempt
        return db.query(StripeCheckoutAttempt.attempt_id).filter(
            StripeCheckoutAttempt.event_id == event_id).first() is not None
    return False
