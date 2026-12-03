"""Bounded, read-only Stripe Connect accounting evidence collection.

This is a provider statement, NOT an invoice, a tax return, or permission to
transfer funds. Never mutate the payment ledger from a provider statement:
checkout fulfilment and refunds require their independently signed webhooks.
"""
from __future__ import annotations

import re
from datetime import datetime, timezone
from urllib.parse import urlencode

from demo_stripe_provider import _request, mode
from demo_stripe_sandbox import StripeSandboxError

MAX_PAGES = 5
PAGE_SIZE = 100


def _reference(value: object, prefix: str) -> bool:
    return (isinstance(value, str) and value.startswith(prefix) and
            8 <= len(value) <= 120 and bool(re.fullmatch(r"[A-Za-z0-9_]+", value)))


def _int(value: object) -> bool:
    # bool is a subclass of int; Stripe amounts must never accept booleans.
    return type(value) is int and -9_000_000_000_000 <= value <= 9_000_000_000_000


def normalize_balance_transaction(raw: object, *, live: bool) -> dict:
    """Fail closed on malformed amounts, nested objects and foreign modes."""
    if not isinstance(raw, dict) or raw.get("object") != "balance_transaction" or not _reference(raw.get("id"), "txn_"):
        raise StripeSandboxError("stripe_balance_row_invalid")
    amount, fee, net = raw.get("amount"), raw.get("fee"), raw.get("net")
    currency, when = raw.get("currency"), raw.get("created")
    if (not all(_int(x) for x in (amount, fee, net)) or net != amount - fee or
            # Stripe BalanceTransaction does not normally expose livemode. The
            # authenticated, mode-specific provider key and exact account header
            # establish scope. Reject contradictory flags if present.
            currency not in {"czk", "eur"} or ("livemode" in raw and raw["livemode"] is not live) or
            not _int(when) or not 1_500_000_000 <= when <= 4_102_444_800):
        raise StripeSandboxError("stripe_balance_row_invalid")
    kind = raw.get("reporting_category")
    if not isinstance(kind, str) or not re.fullmatch(r"[a-z_]{1,60}", kind):
        raise StripeSandboxError("stripe_balance_category_invalid")
    source = raw.get("source")
    if source is not None and (not isinstance(source, str) or
                               not re.fullmatch(r"[A-Za-z0-9_]{2,120}", source)):
        raise StripeSandboxError("stripe_balance_source_invalid")
    return {"stripe_txn_id": raw["id"], "amount_minor": amount,
            "fee_minor": fee, "net_minor": net, "currency": currency.upper(),
            "category": kind, "source_reference": source,
            "occurred_at": datetime.fromtimestamp(when, tz=timezone.utc)}


def fetch_balance_statement(account: str, start: datetime, end: datetime) -> tuple[list[dict], bool]:
    """Paginate a fixed UTC period under the seller account; never use a platform balance."""
    if (not _reference(account, "acct_") or start.tzinfo is None or
            end.tzinfo is None or start >= end or
            (end - start).days > 40):
        raise StripeSandboxError("stripe_reconciliation_scope_invalid")
    args = {"limit": PAGE_SIZE, "created[gte]": int(start.timestamp()),
            "created[lt]": int(end.timestamp())}
    collected: list[dict] = []
    seen: set[str] = set()
    for page in range(MAX_PAGES):
        result = _request("GET", "/v1/balance_transactions?" + urlencode(args), account=account)
        data = result.get("data")
        if (not isinstance(data, list) or len(data) > PAGE_SIZE or
                type(result.get("has_more")) is not bool):
            raise StripeSandboxError("stripe_balance_page_invalid")
        for raw in data:
            row = normalize_balance_transaction(raw, live=mode() == "live")
            if row["stripe_txn_id"] in seen or not start <= row["occurred_at"] < end:
                raise StripeSandboxError("stripe_balance_page_inconsistent")
            seen.add(row["stripe_txn_id"])
            collected.append(row)
        if not result["has_more"]:
            return collected, True
        if not data:
            raise StripeSandboxError("stripe_balance_page_inconsistent")
        args["starting_after"] = data[-1]["id"]
    return collected, False  # Incomplete; MUST NOT show as reconciled.


def statement_totals(rows: list[dict], currency: str) -> dict:
    selected = [r for r in rows if r["currency"] == currency]
    sales = sum(r["amount_minor"] for r in selected if r["category"] == "charge")
    refunds = -sum(r["amount_minor"] for r in selected if r["category"] == "refund")
    # Fees may arise on different Stripe transaction types, not just charges.
    fees = sum(r["fee_minor"] for r in selected) - sum(
        r["amount_minor"] for r in selected if r["category"] == "stripe_fee")
    payouts = -sum(r["amount_minor"] for r in selected if r["category"] == "payout")
    return {"provider_charge_minor": sales, "provider_refund_minor": refunds,
            "provider_fee_minor": fees, "provider_payout_outflow_minor": payouts,
            "provider_balance_net_minor": sum(r["net_minor"] for r in selected),
            "transaction_count": len(selected)}


def fetch_payout_statement(account: str, start: datetime, end: datetime) -> tuple[list[dict], bool]:
    """Read Stripe payout statuses, never assume balance outflow reached a bank."""
    if (not _reference(account, "acct_") or start.tzinfo is None or
            end.tzinfo is None or start >= end or (end-start).days > 40):
        raise StripeSandboxError("stripe_reconciliation_scope_invalid")
    args = {"limit": PAGE_SIZE, "created[gte]": int(start.timestamp()),
            "created[lt]": int(end.timestamp())}
    results: list[dict] = []
    seen: set[str] = set()
    for _ in range(MAX_PAGES):
        page = _request("GET", "/v1/payouts?" + urlencode(args), account=account)
        data = page.get("data")
        if not isinstance(data, list) or len(data) > PAGE_SIZE or type(page.get("has_more")) is not bool:
            raise StripeSandboxError("stripe_payout_page_invalid")
        for raw in data:
            if not isinstance(raw, dict):
                raise StripeSandboxError("stripe_payout_invalid")
            identity, amount, when = raw.get("id"), raw.get("amount"), raw.get("created")
            if (not _reference(identity, "po_") or identity in seen or
                    not _int(amount) or amount <= 0 or raw.get("currency") not in {"czk", "eur"} or
                    raw.get("livemode") is not (mode() == "live") or
                    raw.get("status") not in {"pending", "in_transit", "paid", "failed", "canceled"} or
                    not _int(when) or not int(start.timestamp()) <= when < int(end.timestamp())):
                raise StripeSandboxError("stripe_payout_invalid")
            seen.add(identity)
            results.append({"id": identity, "amount_minor": amount,
                            "currency": raw["currency"].upper(), "status": raw["status"]})
        if not page["has_more"]:
            return results, True
        if not data:
            raise StripeSandboxError("stripe_payout_page_invalid")
        args["starting_after"] = data[-1]["id"]
    return results, False


def payout_totals(rows: list[dict], currency: str) -> dict:
    own = [row for row in rows if row["currency"] == currency]
    return {"payout_status_complete": True,
            "payout_stripe_paid_minor": sum(r["amount_minor"] for r in own if r["status"] == "paid"),
            "payout_in_flight_minor": sum(r["amount_minor"] for r in own
                                         if r["status"] in {"pending", "in_transit"}),
            "payout_failed_minor": sum(r["amount_minor"] for r in own
                                       if r["status"] in {"failed", "canceled"})}
