"""Fail-closed admission policy for events with a nonzero ticket price.

An old registration-only QR is not evidence of payment. The Stripe path must
only set ``stripe_connect``/``paid`` after independent provider verification.
"""
from decimal import Decimal, InvalidOperation


def entry_eligible(ticket, event) -> bool:
    if event is None or getattr(event, "is_cancelled", False):
        return False
    if getattr(ticket, "ticket_status", None) != "active":
        return False
    try:
        price = Decimal(str(getattr(event, "price", None)))
    except (InvalidOperation, ValueError, TypeError):
        return False
    if not price.is_finite() or price < 0:
        return False
    if price == 0:
        # Some historic free/demo passes used "paid" as their generic status.
        return getattr(ticket, "payment_status", None) in {"not_required", "paid"}
    return (getattr(ticket, "payment_status", None) == "paid"
            and getattr(ticket, "payment_provider", None) == "stripe_connect")
