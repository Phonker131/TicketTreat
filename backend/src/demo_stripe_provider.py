"""Fail-closed Stripe Connect direct-charge adapter.

All credentials remain server-side. Test and live are mutually exclusive;
live checkout requires an additional explicit operational launch switch.
"""
from __future__ import annotations

import os
from urllib.parse import urlparse

import requests

from demo_stripe_sandbox import (ExpectedCheckout, StripeSandboxError,
                                  _check_expected, _SESSION, checkout_form,
                                  verify_connect_webhook)


def mode() -> str:
    value = os.getenv("STRIPE_CHECKOUT_MODE", "disabled").strip().lower()
    if value not in {"disabled", "test", "live"}:
        raise StripeSandboxError("stripe_mode_invalid")
    if value == "disabled":
        return value
    environment = os.getenv("APP_ENV", "development").strip().lower()
    if value == "test" and (environment == "production" or
                            os.getenv("STRIPE_SANDBOX_ENABLED") != "true"):
        raise StripeSandboxError("stripe_test_environment_forbidden")
    if value == "live" and (environment != "production" or
                            os.getenv("STRIPE_LIVE_CHECKOUT_APPROVED") != "YES"):
        raise StripeSandboxError("stripe_live_launch_not_approved")
    return value


def _secret() -> str:
    value = mode()
    if value == "disabled":
        raise StripeSandboxError("stripe_checkout_disabled")
    env = "STRIPE_TEST_SECRET_KEY" if value == "test" else "STRIPE_LIVE_SECRET_KEY"
    key = os.getenv(env, "").strip()
    if not key.startswith("sk_" + value + "_") or len(key) < 24:
        raise StripeSandboxError("stripe_credentials_missing")
    return key


def _request(verb: str, path: str, *, account: str | None = None,
             data: dict | None = None, idempotency_key: str | None = None) -> dict:
    headers = {"Authorization": f"Bearer {_secret()}"}
    if account:
        headers["Stripe-Account"] = account
    if idempotency_key:
        headers["Idempotency-Key"] = idempotency_key
    try:
        response = requests.request(verb, "https://api.stripe.com" + path,
                                    headers=headers, data=data, timeout=12)
        response.raise_for_status()
        result = response.json()
    except (requests.RequestException, ValueError):
        raise StripeSandboxError("stripe_provider_unavailable") from None
    if not isinstance(result, dict):
        raise StripeSandboxError("invalid_provider_response")
    return result


def account_ready(connected_account: str) -> bool:
    """Check *current provider* KYC/charges/payouts; DB flags are not proof.

    Current integration supports Stripe Accounts v1. V2 accounts require
    a separately reviewed V2 readiness adapter; unknown shapes fail closed.
    """
    if not isinstance(connected_account, str) or not connected_account.startswith("acct_"):
        return False
    result = _request("GET", "/v1/accounts/" + connected_account)
    return (result.get("id") == connected_account and
            result.get("object") == "account" and
            result.get("charges_enabled") is True and
            result.get("payouts_enabled") is True and
            result.get("details_submitted") is True and
            result.get("livemode") is (mode() == "live") and
            not (result.get("requirements") or {}).get("currently_due"))


def create_session(expected: ExpectedCheckout, *, title: str,
                   web_origin: str, expires_at: int) -> dict:
    _check_expected(expected)
    form = checkout_form(expected, title, web_origin, expires_at=expires_at)
    result = _request("POST", "/v1/checkout/sessions", account=expected.connected_account,
                      data=form, idempotency_key="tt-checkout-v1-" + expected.attempt_id)
    kind = "cs_live_" if mode() == "live" else "cs_test_"
    if (not isinstance(result.get("id"), str) or
            not _SESSION.fullmatch(result["id"]) or
            not result["id"].startswith(kind) or
            result.get("livemode") is not (mode() == "live") or
            result.get("mode") != "payment"):
        raise StripeSandboxError("invalid_provider_response")
    url = urlparse(str(result.get("url", "")))
    if (url.scheme != "https" or url.hostname != "checkout.stripe.com" or
            url.username or url.password or url.fragment):
        raise StripeSandboxError("invalid_provider_checkout_url")
    return {"id": result["id"], "url": result["url"]}


def retrieve_session(expected: ExpectedCheckout) -> dict:
    _check_expected(expected)
    if not _SESSION.fullmatch(expected.session_id):
        raise StripeSandboxError("invalid_checkout_session_id")
    return _request("GET", "/v1/checkout/sessions/" + expected.session_id,
                    account=expected.connected_account)


def retrieve_charge(connected_account: str, charge_id: str) -> dict:
    """Independently verify a direct-charge refund under seller's account."""
    if (not connected_account.startswith("acct_") or
            not isinstance(charge_id, str) or not charge_id.startswith("ch_") or
            not charge_id[3:].replace("_", "").isalnum() or len(charge_id) > 120):
        raise StripeSandboxError("invalid_charge_reference")
    return _request("GET", "/v1/charges/" + charge_id, account=connected_account)


def signed_event(payload: bytes, signature: str) -> dict:
    setting = "STRIPE_CONNECT_TEST_WEBHOOK_SECRET" if mode() == "test" else "STRIPE_CONNECT_LIVE_WEBHOOK_SECRET"
    return verify_connect_webhook(payload, signature, os.getenv(setting, ""),
                                  livemode=mode() == "live")
