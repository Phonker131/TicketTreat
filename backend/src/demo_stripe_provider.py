"""Fail-closed Stripe Connect direct-charge adapter.

All credentials remain server-side. Test and live are mutually exclusive;
live checkout requires an additional explicit operational launch switch.
"""
from __future__ import annotations

import os
import hmac
import hashlib
import re
import logging

import requests

from demo_stripe_sandbox import (ExpectedCheckout, StripeSandboxError,
                                  _check_expected, _SESSION, checkout_form,
                                  verify_connect_webhook)

LOG = logging.getLogger("tickettreat.stripe")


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
    if not key.startswith(("sk_" + value + "_", "rk_" + value + "_")) or len(key) < 24:
        raise StripeSandboxError("stripe_credentials_missing")
    return key


def publishable_key() -> str:
    current = mode()
    if current == "disabled":
        raise StripeSandboxError("stripe_checkout_disabled")
    name = "STRIPE_TEST_PUBLISHABLE_KEY" if current == "test" else "STRIPE_LIVE_PUBLISHABLE_KEY"
    value = os.getenv(name, "").strip()
    if not value.startswith("pk_" + current + "_") or not 24 <= len(value) <= 240:
        raise StripeSandboxError("stripe_publishable_key_missing")
    return value


def _request(verb: str, path: str, *, account: str | None = None,
             data: dict | None = None, params: dict | None = None,
             idempotency_key: str | None = None) -> dict:
    headers = {"Authorization": f"Bearer {_secret()}"}
    if path.startswith("/v2/") or path == "/v1/checkout/sessions":
        headers["Stripe-Version"] = "2026-11-18.endive"
    if account:
        headers["Stripe-Account"] = account
    if idempotency_key:
        headers["Idempotency-Key"] = idempotency_key
    try:
        response = requests.request(verb, "https://api.stripe.com" + path,
                                    headers=headers, params=params, data=data, timeout=12, allow_redirects=False)
        if 300 <= response.status_code < 400:
            raise StripeSandboxError("stripe_redirect_forbidden")
        response.raise_for_status()
        result = response.json()
    except requests.HTTPError as error:
        # Never log credentials or Stripe's response body. The status code is
        # not enough to distinguish invalid API version/parameters from wrong
        # account ownership. Only standard non-sensitive error classifiers are
        # retained; never emit the Stripe message, request URL or key.
        diagnostic_endpoint = ("account_v2" if path.startswith("/v2/core/accounts/")
                               else "checkout_session" if path == "/v1/checkout/sessions"
                               else None)
        if diagnostic_endpoint:
            failure = {}
            if error.response is not None:
                try:
                    document = error.response.json()
                    failure = (document.get("error") or {}) if isinstance(document, dict) else {}
                except (ValueError, AttributeError, TypeError):
                    pass
            if not isinstance(failure, dict):
                failure = {}
            def safe_classifier(value: object) -> str:
                return value if isinstance(value, str) and re.fullmatch(r"[a-z_]{1,60}", value) else "unknown"
            LOG.warning("stripe_api_request_failed endpoint=%s http_status=%s type=%s code=%s param=%s",
                        diagnostic_endpoint,
                        error.response.status_code if error.response is not None else "unknown",
                        safe_classifier(failure.get("type")),
                        safe_classifier(failure.get("code")),
                        safe_classifier(failure.get("param")))
        raise StripeSandboxError("stripe_provider_unavailable") from None
    except (requests.RequestException, ValueError):
        raise StripeSandboxError("stripe_provider_unavailable") from None
    if not isinstance(result, dict):
        raise StripeSandboxError("invalid_provider_response")
    return result


def create_merchant_account(*, country: str, entity_type: str,
                            email: str, name: str, owner_id: int,
                            dashboard: str) -> str:
    """New Accounts v2 merchant, Stripe-managed fees and negative balances.

    Idempotency is keyed to a previously persisted immutable onboarding intent.
    Creating an account does not activate payments or bypass Stripe KYC.
    """
    # Stripe-managed fee collection and negative-balance liability are not
    # supported with an Express dashboard. Only provision full-dashboard
    # merchants, even though they can manage payments through embedded UI.
    if (country != "CZ" or entity_type not in {"individual", "company"} or
            dashboard != "full" or
            not isinstance(owner_id, int) or owner_id <= 0 or
            not isinstance(email, str) or not 3 <= len(email) <= 255 or "@" not in email or
            not isinstance(name, str) or not 2 <= len(name) <= 255):
        raise StripeSandboxError("invalid_merchant_provisioning")
    payload = {
        "contact_email": email, "display_name": name,
        "dashboard": dashboard, "identity": {"country": country, "entity_type": entity_type},
        "configuration": {"merchant": {"capabilities": {"card_payments": {"requested": True}}}},
        "defaults": {"currency": "czk", "responsibilities": {
            "fees_collector": "stripe", "losses_collector": "stripe"}},
    }
    headers = {"Authorization": f"Bearer {_secret()}",
               "Stripe-Version": "2026-11-18.endive",
               "Idempotency-Key": f"tt-merchant-cz-owner-{owner_id}-v1"}
    try:
        response = requests.post("https://api.stripe.com/v2/core/accounts",
                                 json=payload, headers=headers, timeout=15, allow_redirects=False)
        if 300 <= response.status_code < 400:
            raise StripeSandboxError("stripe_redirect_forbidden")
        response.raise_for_status()
        account = response.json()
    except (requests.RequestException, ValueError):
        raise StripeSandboxError("stripe_account_provision_unavailable") from None
    account_id = account.get("id") if isinstance(account, dict) else None
    if (not isinstance(account_id, str) or
            not re.fullmatch(r"acct_[A-Za-z0-9]{8,64}", account_id)):
        raise StripeSandboxError("invalid_provisioned_account")
    return account_id


def account_ready(connected_account: str) -> bool:
    """Check *current provider* KYC/charges/payouts; DB flags are not proof.

    Accounts v2 merchant capability status is authoritative for direct charges.
    Unknown shapes and unavailable Stripe connections always fail closed.
    """
    if (not isinstance(connected_account, str) or
            not re.fullmatch(r"acct_[A-Za-z0-9]{8,64}", connected_account)):
        return False
    try:
        expected_mode = mode()
        if expected_mode not in {"test", "live"}:
            return False
        # Accounts v2 omits configuration unless explicitly requested. Arrays
        # in v2 GET query params use numeric indexes (include[0]), not the
        # unindexed v1-style include[] syntax, which Stripe rejects with 400
        # invalid_fields. Without include every merchant appears unready.
        result = _request("GET", "/v2/core/accounts/" + connected_account,
                          params={"include[0]": "configuration.merchant", "include[1]": "defaults"})
    except StripeSandboxError:
        return False
    def mapping(value):
        return value if isinstance(value, dict) else {}

    result = mapping(result)
    merchant = mapping(mapping(result.get("configuration")).get("merchant"))
    capabilities = mapping(merchant.get("capabilities"))
    card = mapping(capabilities.get("card_payments"))
    payout = mapping(mapping(capabilities.get("stripe_balance")).get("payouts"))
    responsibilities = mapping(mapping(result.get("defaults")).get("responsibilities"))
    # Direct charges and zero fees alone do not eliminate platform loss liability.
    # Fail closed on missing, unexpected or application-owned responsibility.
    safe_model = (isinstance(responsibilities, dict) and
                  responsibilities.get("losses_collector") == "stripe" and
                  responsibilities.get("fees_collector") == "stripe" and
                  responsibilities.get("requirements_collector") == "stripe" and
                  result.get("dashboard") == "full" and
                  result.get("closed") is False)
    ready = (safe_model and result.get("id") == connected_account and
             card.get("status") == "active" and payout.get("status") == "active" and
             result.get("livemode") is (expected_mode == "live"))
    if not ready:
        LOG.warning("stripe_v2_merchant_not_ready card=%s payouts=%s",
                    card.get("status"), payout.get("status"))
    return ready


def create_session(expected: ExpectedCheckout, *, title: str,
                   web_origin: str, expires_at: int) -> dict:
    _check_expected(expected)
    key = publishable_key()
    if mode() == "live" and web_origin not in {"https://tickettreat.eu", "https://tickettreat.eu/"}:
        raise StripeSandboxError("invalid_live_public_origin")
    form = checkout_form(expected, title, web_origin, expires_at=expires_at, embedded=True)
    result = _request("POST", "/v1/checkout/sessions", account=expected.connected_account,
                      data=form, idempotency_key="tt-checkout-v1-" + expected.attempt_id)
    kind = "cs_live_" if mode() == "live" else "cs_test_"
    if (not isinstance(result.get("id"), str) or
            not _SESSION.fullmatch(result["id"]) or
            not result["id"].startswith(kind) or
            result.get("livemode") is not (mode() == "live") or
            result.get("mode") != "payment"):
        raise StripeSandboxError("invalid_provider_response")
    return embedded_session(result, expected.connected_account, key)


def embedded_session(result: dict, account: str, key: str | None = None) -> dict:
    """Validate secrets even on idempotent retrieval; do not persist bearer tokens."""
    secret = result.get("client_secret")
    session_id = result.get("id")
    # Stripe Checkout's secret is an opaque, versioned bearer token. Current
    # releases can return a longer (JWT-like) suffix with punctuation. Never
    # assume the suffix is alphanumeric; validate bounded printable ASCII and
    # that it belongs to exactly the server-created Session ID instead.
    secret_shape = (isinstance(secret, str) and 32 <= len(secret) <= 1024 and
                    secret.isascii() and all(33 <= ord(char) <= 126 for char in secret))
    id_shape = isinstance(session_id, str) and bool(_SESSION.fullmatch(session_id))
    secret_prefix_matches_id = (isinstance(secret, str) and id_shape and
                                secret.startswith(session_id + "_secret_"))
    secret_belongs_to_id = (secret_shape and secret_prefix_matches_id and
                            len(secret) >= len(session_id) + len("_secret_") + 20)
    valid_mode = result.get("mode") == "payment"
    valid_ui_mode = result.get("ui_mode") == "embedded_page"
    valid_livemode = result.get("livemode") is (mode() == "live")
    if not (secret_shape and id_shape and secret_belongs_to_id and valid_mode and
            valid_ui_mode and valid_livemode):
        # Client secrets and session identifiers are bearer credentials and
        # must never appear in logs. Keep only boolean rejection classifiers.
        LOG.warning("stripe_checkout_response_rejected secret_present=%s secret_string=%s "
                    "secret_len=%s secret_shape=%s id_shape=%s secret_prefix_matches_id=%s "
                    "mode_ok=%s ui_mode_ok=%s livemode_ok=%s",
                    "client_secret" in result, isinstance(secret, str),
                    len(secret) if isinstance(secret, str) else 0,
                    secret_shape, id_shape, secret_prefix_matches_id,
                    valid_mode, valid_ui_mode, valid_livemode)
        raise StripeSandboxError("invalid_provider_embedded_checkout")
    return {"id": result["id"], "client_secret": secret,
            "connected_account": account, "publishable_key": key or publishable_key()}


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


def retrieve_dispute(connected_account: str, dispute_id: str) -> dict:
    """Independently check a dispute inside the merchant's Stripe account."""
    if (not isinstance(connected_account, str) or not connected_account.startswith("acct_") or
            not isinstance(dispute_id, str) or not re.fullmatch(r"dp_[A-Za-z0-9_]{8,117}", dispute_id)):
        raise StripeSandboxError("invalid_dispute_reference")
    return _request("GET", "/v1/disputes/" + dispute_id, account=connected_account)


def signed_event(payload: bytes, signature: str) -> dict:
    setting = "STRIPE_CONNECT_TEST_WEBHOOK_SECRET" if mode() == "test" else "STRIPE_CONNECT_LIVE_WEBHOOK_SECRET"
    return verify_connect_webhook(payload, signature, os.getenv(setting, ""),
                                  livemode=mode() == "live")


def payout_destination_ready(connected_account: str) -> bool:
    """Live pilot: independently compare the sole external bank destination.
    The approved digest is set out of band after independent review. Missing
    provider visibility, a new bank/card, or changed default blocks sales.
    Never log or return the raw fingerprint or any bank details.
    """
    expected = os.getenv("STRIPE_PILOT_PAYOUT_SHA256", "")
    if (not re.fullmatch(r"[a-f0-9]{64}", expected)
            or not re.fullmatch(r"acct_[A-Za-z0-9]{8,64}", connected_account or "")
            or connected_account != os.getenv("STRIPE_PILOT_CONNECTED_ACCOUNT")):
        return False
    try:
        if mode() != "live":
            return False
        result = _request("GET", "/v1/accounts/" + connected_account + "/external_accounts",
                          params={"limit": 100})
    except StripeSandboxError:
        return False
    data = result.get("data")
    if result.get("object") != "list" or result.get("has_more") is not False or not isinstance(data, list) or len(data) != 1:
        return False
    bank = data[0]
    if not isinstance(bank, dict):
        return False
    bank_id, fingerprint = bank.get("id"), bank.get("fingerprint")
    if (bank.get("object") != "bank_account"
            or not isinstance(bank_id, str) or not re.fullmatch(r"ba_[A-Za-z0-9]{8,120}", bank_id)
            or not isinstance(fingerprint, str) or not re.fullmatch(r"[A-Za-z0-9]{8,128}", fingerprint)
            or bank.get("account", connected_account) != connected_account
            or bank.get("country") != "CZ" or bank.get("currency") != "czk"
            or bank.get("default_for_currency") is not True
            or bank.get("status") not in {"new", "validated", "verified"}):
        return False
    digest = hashlib.sha256(f"{connected_account}|{bank_id}|{fingerprint}|CZ|czk".encode("ascii")).hexdigest()
    return hmac.compare_digest(digest, expected)
