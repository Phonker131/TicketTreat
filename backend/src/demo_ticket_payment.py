"""Admission distinguishes verified Stripe payments from legacy external bookings."""
from decimal import Decimal, InvalidOperation
from demo_stripe_pilot import requires_stripe


def entry_eligible(ticket, event, db=None) -> bool:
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
    status = getattr(ticket, "payment_status", None)
    provider = getattr(ticket, "payment_provider", None)
    if provider == "stripe_connect" or (price > 0 and requires_stripe(getattr(event, "id", None), db)):
        return status == "paid" and provider == "stripe_connect"
    if price == 0:
        return status in {"not_required", "paid"}
    # Historical non-pilot bookings are admission records, never payment proof.
    return provider == "registration_only" and status == "not_collected"
