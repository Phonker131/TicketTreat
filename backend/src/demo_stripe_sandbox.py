"""Stripe Connect *sandbox only* primitives; no live or public payment routes.

This module deliberately cannot issue a ticket or write a finance ledger row.
The caller must first persist a server-owned, capacity-held attempt; only a
verified and independently retrieved paid Session may later authorize issuance.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import time
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from urllib.parse import urlparse

import requests


class StripeSandboxError(ValueError):
    """A safe, non-secret operational error."""


_ACCOUNT = re.compile(r"^acct_[A-Za-z0-9]{8,64}$", re.ASCII)
_ATTEMPT = re.compile(r"^[a-f0-9]{32}$", re.ASCII)
_SESSION = re.compile(r"^cs_(?:test|live)_[A-Za-z0-9_]{8,160}$", re.ASCII)


@dataclass(frozen=True)
class ExpectedCheckout:
    """Snapshot from a server-validated immutable payment attempt, not client JSON."""

    attempt_id: str
    event_id: int
    guest_id: int
    owner_id: int
    connected_account: str
    amount_minor: int
    currency: str
    session_id: str = ""


def exact_minor_units(amount: object, currency: str) -> int:
    """No float, silent rounding, negative or unknown currency amounts."""
    if currency not in {"CZK", "EUR"} or isinstance(amount, (float, bool)):
        raise StripeSandboxError("invalid_ticket_price")
    try:
        number = Decimal(str(amount))
        cents = number * 100
    except (InvalidOperation, ValueError, TypeError):
        raise StripeSandboxError("invalid_ticket_price") from None
    if not cents.is_finite() or cents != cents.to_integral_value() or not 50 <= cents <= 99_999_999:
        raise StripeSandboxError("invalid_ticket_price")
    return int(cents)


def _check_expected(expected: ExpectedCheckout) -> None:
    if (not _ATTEMPT.fullmatch(expected.attempt_id)
            or not _ACCOUNT.fullmatch(expected.connected_account)
            or any(isinstance(v, bool) or not isinstance(v, int) or v <= 0
                   for v in (expected.event_id, expected.guest_id, expected.owner_id))
            or isinstance(expected.amount_minor, bool)
            or not isinstance(expected.amount_minor, int)
            or not 50 <= expected.amount_minor <= 99_999_999
            or expected.currency not in {"CZK", "EUR"}):
        raise StripeSandboxError("invalid_checkout_attempt")


def _test_secret() -> str:
    # Fail closed if a production deployment accidentally gets a test flag.
    if os.getenv("APP_ENV", "").strip().lower() == "production":
        raise StripeSandboxError("sandbox_unavailable_in_production")
    if os.getenv("STRIPE_SANDBOX_ENABLED", "").strip().lower() != "true":
        raise StripeSandboxError("stripe_sandbox_disabled")
    secret = os.getenv("STRIPE_TEST_SECRET_KEY", "").strip()
    if not secret.startswith(("sk_test_", "rk_test_")) or len(secret) < 20:
        raise StripeSandboxError("stripe_test_credentials_missing")
    return secret


def _trusted_origin(raw: str) -> str:
    parsed = urlparse(raw)
    if (parsed.scheme != "https" or not parsed.hostname
            or parsed.username or parsed.password or parsed.query or parsed.fragment
            or parsed.path not in {"", "/"} or parsed.port not in {None, 443}):
        raise StripeSandboxError("invalid_public_web_origin")
    return f"https://{parsed.hostname}"


def checkout_form(expected: ExpectedCheckout, title: str, web_origin: str,
                  *, expires_at: int | None = None, embedded: bool = False) -> dict[str, str]:
    _check_expected(expected)
    if not isinstance(title, str) or not 1 <= len(title.strip()) <= 180:
        raise StripeSandboxError("invalid_checkout_title")
    origin = _trusted_origin(web_origin)
    form = {
        "mode": "payment",
        "client_reference_id": expected.attempt_id,
        "line_items[0][price_data][currency]": expected.currency.lower(),
        "line_items[0][price_data][unit_amount]": str(expected.amount_minor),
        "line_items[0][price_data][product_data][name]": title.strip(),
        "line_items[0][quantity]": "1",
        "metadata[tt_attempt]": expected.attempt_id,
        "metadata[tt_event]": str(expected.event_id),
        "metadata[tt_owner]": str(expected.owner_id),
        "metadata[tt_guest]": str(expected.guest_id),
        # Deliberately NO application_fee_amount: TicketTreat commission is 0.
    }
    if embedded:
        # Newer Checkout APIs accept a stable, integration-scoped identifier.
        # The eight letters are derived from the random attempt ID so Stripe
        # idempotent retries always submit the exact same form.
        alphabet = "abcdefghijklmnopqrstuvwxyz"
        suffix = "".join(alphabet[byte % 26] for byte in
                         hashlib.sha256(bytes.fromhex(expected.attempt_id)).digest()[:8])
        form["integration_identifier"] = "tickettreat_web_" + suffix
        # Stripe's 2026-03-25+ Checkout API replaced `embedded` with
        # `embedded_page` (old value is rejected with HTTP 400 on ui_mode).
        form["ui_mode"] = "embedded_page"
        form["return_url"] = f"{origin}/checkout/{expected.event_id}?checkout=returned"
        form["redirect_on_completion"] = "if_required"
    else:
        form["success_url"] = f"{origin}/tickets?checkout=pending"
        form["cancel_url"] = f"{origin}/checkout/{expected.event_id}?checkout=cancelled"
    if expires_at is not None:
        if type(expires_at) is not int or expires_at < int(time.time()) + 60:
            raise StripeSandboxError("invalid_session_expiry")
        form["expires_at"] = str(expires_at)
    return form


def create_test_session(expected: ExpectedCheckout, *, title: str, web_origin: str) -> dict:
    """Direct charge on the connected account, never on TicketTreat balance."""
    form = checkout_form(expected, title, web_origin)
    secret = _test_secret()
    try:
        response = requests.post(
            "https://api.stripe.com/v1/checkout/sessions",
            data=form,
            headers={"Authorization": f"Bearer {secret}",
                     "Stripe-Account": expected.connected_account,
                     "Idempotency-Key": f"tt-sandbox-{expected.attempt_id}"},
            timeout=12,
        )
        response.raise_for_status()
        result = response.json()
    except (requests.RequestException, ValueError):
        raise StripeSandboxError("stripe_provider_unavailable") from None
    if (not isinstance(result, dict)
            or not isinstance(result.get("id"), str)
            or not _SESSION.fullmatch(result["id"])
            or result.get("livemode") is not False
            or result.get("mode") != "payment"):
        raise StripeSandboxError("invalid_provider_response")
    url = urlparse(str(result.get("url", "")))
    if url.scheme != "https" or url.hostname != "checkout.stripe.com" or url.username or url.password:
        raise StripeSandboxError("invalid_provider_checkout_url")
    return {"id": result["id"], "url": result["url"]}


def verify_connect_webhook(payload: bytes, signature: str, secret: str,
                           *, now: int | None = None, livemode: bool = False) -> dict:
    """Verify exact raw body before parsing; replay window <= five minutes."""
    if not isinstance(payload, bytes) or len(payload) > 128 * 1024 or not payload:
        raise StripeSandboxError("invalid_webhook_payload")
    if not isinstance(secret, str) or not secret.startswith("whsec_") or len(secret) < 12:
        raise StripeSandboxError("missing_webhook_secret")
    if not isinstance(signature, str) or len(signature) > 2048:
        raise StripeSandboxError("invalid_webhook_signature")
    fields = [part.strip().split("=", 1) for part in signature.split(",")]
    stamps = [part[1] for part in fields if len(part) == 2 and part[0] == "t"]
    signatures = [part[1] for part in fields if len(part) == 2 and part[0] == "v1"]
    if len(stamps) != 1 or not stamps[0].isdigit() or len(stamps[0]) > 12:
        raise StripeSandboxError("invalid_webhook_signature")
    timestamp = int(stamps[0])
    clock = int(time.time() if now is None else now)
    if abs(clock - timestamp) > 300:
        raise StripeSandboxError("webhook_timestamp_expired")
    signed = str(timestamp).encode("ascii") + b"." + payload
    expected = hmac.new(secret.encode("utf-8"), signed, hashlib.sha256).hexdigest()
    if not any(len(value) == 64 and hmac.compare_digest(value, expected)
               for value in signatures):
        raise StripeSandboxError("invalid_webhook_signature")
    try:
        event = json.loads(payload)
    except (ValueError, UnicodeDecodeError):
        raise StripeSandboxError("invalid_webhook_payload") from None
    if (not isinstance(event, dict) or event.get("livemode") is not livemode
            or not _ACCOUNT.fullmatch(str(event.get("account", "")))
            or not isinstance(event.get("id"), str)
            or not event["id"].startswith("evt_")):
        raise StripeSandboxError("invalid_connect_event")
    return event


def validate_paid_session(event: dict, session: dict, expected: ExpectedCheckout,
                          *, livemode: bool = False) -> None:
    """Validate signed event AND independently retrieved Checkout session."""
    _check_expected(expected)
    if not _SESSION.fullmatch(expected.session_id):
        raise StripeSandboxError("invalid_checkout_session_id")
    if (event.get("type") not in {"checkout.session.completed", "checkout.session.async_payment_succeeded"}
            or event.get("livemode") is not livemode
            or event.get("account") != expected.connected_account
            or not isinstance(event.get("data"), dict)
            or not isinstance(event["data"].get("object"), dict)
            or event["data"]["object"].get("id") != expected.session_id):
        raise StripeSandboxError("mismatched_checkout_event")
    metadata = session.get("metadata") if isinstance(session, dict) else None
    if (not isinstance(metadata, dict)
            or session.get("id") != expected.session_id
            or session.get("object") != "checkout.session"
            or session.get("livemode") is not livemode
            or session.get("mode") != "payment"
            or session.get("status") != "complete"
            or session.get("payment_status") != "paid"
            or session.get("client_reference_id") != expected.attempt_id
            or session.get("currency") != expected.currency.lower()
            or type(session.get("amount_total")) is not int
            or session["amount_total"] != expected.amount_minor
            or not isinstance(session.get("payment_intent"), str)
            or not session["payment_intent"].startswith("pi_")
            or metadata.get("tt_attempt") != expected.attempt_id
            or metadata.get("tt_event") != str(expected.event_id)
            or metadata.get("tt_guest") != str(expected.guest_id)
            or metadata.get("tt_owner") != str(expected.owner_id)):
        raise StripeSandboxError("checkout_reconciliation_mismatch")


def verified_refund_delta(charge: dict, *, charge_id: str, payment_intent_id: str,
                          expected: ExpectedCheckout, previous_refunded: int,
                          livemode: bool = False) -> tuple[int, bool]:
    """Return verified *additional* refund and full-refund flag.

    Stripe charge.amount_refunded is cumulative, not the delta in this event.
    Never infer any refund from the buyer redirect or an organizer checkbox.
    """
    _check_expected(expected)
    if (not isinstance(charge, dict) or charge.get("object") != "charge" or
            charge.get("id") != charge_id or
            charge.get("payment_intent") != payment_intent_id or
            charge.get("livemode") is not livemode or
            charge.get("currency") != expected.currency.lower() or
            type(charge.get("amount")) is not int or
            charge["amount"] != expected.amount_minor or
            type(charge.get("amount_refunded")) is not int or
            type(previous_refunded) is not int or previous_refunded < 0 or
            not previous_refunded <= charge["amount_refunded"] <= expected.amount_minor):
        raise StripeSandboxError("refund_reconciliation_mismatch")
    return (charge["amount_refunded"] - previous_refunded,
            charge["amount_refunded"] == expected.amount_minor)


def retrieve_test_session(expected: ExpectedCheckout) -> dict:
    """Re-fetch from Stripe using the same connected-account scope."""
    _check_expected(expected)
    if not _SESSION.fullmatch(expected.session_id):
        raise StripeSandboxError("invalid_checkout_session_id")
    secret = _test_secret()
    try:
        response = requests.get(
            f"https://api.stripe.com/v1/checkout/sessions/{expected.session_id}",
            headers={"Authorization": f"Bearer {secret}",
                     "Stripe-Account": expected.connected_account},
            timeout=12,
        )
        response.raise_for_status()
        result = response.json()
    except (requests.RequestException, ValueError):
        raise StripeSandboxError("stripe_provider_unavailable") from None
    if not isinstance(result, dict):
        raise StripeSandboxError("invalid_provider_response")
    return result
