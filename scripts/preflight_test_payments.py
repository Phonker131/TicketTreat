"""Read-only, fail-closed staging gate before a real Stripe *test* payment.

Usage (from repository root, with staging-only environment variables):
  python scripts/preflight_test_payments.py
  python scripts/preflight_test_payments.py --check-db --check-provider

Does not create charges, accounts, webhooks, tables, or migrations. No keys,
URLs containing credentials, customer data or database errors are printed.
Passing this preflight is necessary, not sufficient, for an end-to-end test:
backup/restore rehearsal, test frontend, published test contract, seller KYC
and signed webhook delivery still need an operator's observed evidence.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from pathlib import Path
from urllib.parse import urlparse


ROOT = Path(__file__).resolve().parents[1]
MIGRATIONS = ROOT / "backend" / "migrations"
REQUIRED_MIGRATIONS = (
    "20261125_zzzzz_finance_foundation.sql",
    "20261125_zzzzzz_finance_expenses_and_owner_guard.sql",
    "20261129_stripe_checkout_attempts.sql",
    "20261129_stripe_organizer_onboarding.sql",
    "20261129_zz_stripe_provider_statement.sql",
    "20261129_zzz_finance_document_pdf_archive.sql",
    "20261201_event_collaborations.sql",
    "20261203_stripe_payout_security.sql",
    "20261203_zz_stripe_attempt_identity.sql",
    "20261203_zzz_econtract_evidence.sql",
    "20261203_zzzz_buyer_terms_snapshot.sql",
)
REQUIRED_CONNECT_EVENTS = frozenset({
    "checkout.session.completed", "checkout.session.async_payment_succeeded",
    "charge.refunded", "charge.dispute.created", "charge.dispute.updated", "charge.dispute.closed",
    "account.external_account.created", "account.external_account.updated",
    "account.external_account.deleted", "account.application.deauthorized",
})
REQUIRED_TABLES = frozenset({
    "tt_organizer_finance_profiles", "tt_finance_ledger",
    "tt_finance_document_payloads", "tt_finance_documents",
    "tt_finance_expense_entries", "tt_stripe_checkout_attempts",
    "tt_stripe_webhook_receipts", "tt_stripe_account_provisions",
    "tt_stripe_balance_evidence", "tt_stripe_reconciliation_runs",
    "tt_organizer_contract_versions", "tt_organizer_contract_acceptances",
    "tt_contract_signing_approvals", "tt_contract_evidence", "tt_event_collaborations",
})
REQUIRED_TRIGGERS = frozenset({
    ("tt_finance_ledger", "tt_finance_ledger_immutable"),
    ("tt_finance_ledger", "tt_finance_ledger_owner_validation"),
    ("tt_finance_documents", "tt_finance_documents_immutable"),
    ("tt_finance_document_payloads", "tt_finance_document_payloads_immutable"),
    ("tt_finance_expense_entries", "tt_finance_expenses_immutable"),
    ("tt_finance_expense_entries", "tt_finance_expense_insert_validation"),
    ("tt_stripe_balance_evidence", "tt_stripe_balance_evidence_immutable"),
    ("tt_stripe_reconciliation_runs", "tt_stripe_reconciliation_runs_immutable"),
    ("tt_organizer_contract_acceptances", "tt_finance_contract_acceptance_immutable"),
    ("tt_stripe_checkout_attempts", "tt_stripe_attempt_identity_protection"),
    ("tt_stripe_checkout_attempts", "tt_buyer_terms_snapshot_guard_trigger"),
    ("tt_contract_evidence", "tt_contract_evidence_immutable"),
    ("tt_contract_signing_approvals", "tt_contract_approval_immutable"),
})


def check(name: str, passed: bool, fail_reason: str) -> dict:
    return {"name": name, "status": "pass" if passed else "fail",
            "reason": "ok" if passed else fail_reason}


def config_checks(env: dict[str, str]) -> list[dict]:
    """Returns only fixed reason strings, never a credential or user URL."""
    def value(name: str) -> str:
        return env.get(name, "").strip()

    checks = [
        check("staging_environment", value("APP_ENV") == "staging", "not_staging"),
        check("checkout_test_mode", value("STRIPE_CHECKOUT_MODE") == "test", "test_mode_required"),
        check("sandbox_enabled", value("STRIPE_SANDBOX_ENABLED") == "true", "sandbox_disabled"),
        check("embedded_finance_enabled", value("STRIPE_EMBEDDED_FINANCE_ENABLED") == "true",
              "embedded_finance_disabled"),
        check("production_switch_off", value("STRIPE_LIVE_CHECKOUT_APPROVED") != "YES",
              "production_switch_enabled"),
        check("live_secrets_absent", not any(value(name) for name in (
            "STRIPE_LIVE_SECRET_KEY", "STRIPE_LIVE_PUBLISHABLE_KEY",
            "STRIPE_CONNECT_LIVE_WEBHOOK_SECRET")), "live_secret_in_staging"),
    ]
    private = value("STRIPE_TEST_SECRET_KEY")
    public = value("STRIPE_TEST_PUBLISHABLE_KEY")
    webhook = value("STRIPE_CONNECT_TEST_WEBHOOK_SECRET")
    checks += [
        check("test_secret_present", private.startswith(("sk_test_", "rk_test_")) and
              len(private) >= 24, "test_secret_missing_or_wrong_mode"),
        check("test_public_key_present", public.startswith("pk_test_") and
              24 <= len(public) <= 240, "test_public_key_missing_or_wrong_mode"),
        check("test_webhook_secret_present", webhook.startswith("whsec_") and
              len(webhook) >= 12, "test_webhook_secret_missing"),
    ]
    try:
        origin = urlparse(value("STRIPE_PUBLIC_WEB_ORIGIN"))
        valid_origin = (origin.scheme == "https" and bool(origin.hostname) and
                        not origin.username and not origin.password and
                        not origin.query and not origin.fragment and
                        origin.path in {"", "/"} and origin.port in {None, 443} and
                        origin.hostname not in {"tickettreat.eu", "www.tickettreat.eu", "localhost"})
    except ValueError:
        valid_origin = False
    checks.append(check("isolated_https_frontend_origin", bool(valid_origin),
                        "isolated_staging_https_origin_required"))
    url = value("DATABASE_URL")
    checks.append(check("postgres_database_configured",
                        url.startswith(("postgresql://", "postgresql+psycopg2://")),
                        "postgres_database_missing"))
    return checks


def schema_checks(database_url: str) -> list[dict]:
    """SELECT-only catalog audit; compare deployed migrations with local digests."""
    if not database_url.startswith(("postgresql://", "postgresql+psycopg2://")):
        return [check("finance_schema", False, "postgres_database_missing")]
    from sqlalchemy import create_engine, inspect, text

    engine = None
    try:
        engine = create_engine(database_url, pool_pre_ping=True, connect_args={"connect_timeout": 5})
        with engine.connect() as conn:
            conn.exec_driver_sql("SET TRANSACTION READ ONLY")
            tables = set(inspect(conn).get_table_names(schema="public"))
            present = REQUIRED_TABLES.issubset(tables)
            checks = [check("finance_tables", present, "required_finance_table_missing")]
            migrations_ok = False
            if "tickettreat_schema_migrations" in tables:
                applied = dict(conn.execute(text(
                    "SELECT filename, checksum FROM tickettreat_schema_migrations")))
                migrations_ok = all(
                    (MIGRATIONS / name).is_file() and
                    applied.get(name) == hashlib.sha256((MIGRATIONS / name).read_bytes()).hexdigest()
                    for name in REQUIRED_MIGRATIONS)
            checks.append(check("migration_checksums", migrations_ok,
                                "finance_migrations_not_applied_or_modified"))
            enabled = set(conn.execute(text("""
                SELECT cls.relname, trg.tgname FROM pg_trigger trg
                JOIN pg_class cls ON cls.oid=trg.tgrelid
                JOIN pg_namespace ns ON ns.oid=cls.relnamespace
                WHERE ns.nspname='public' AND NOT trg.tgisinternal
                  AND trg.tgenabled IN ('O','A')
            """)))
            checks.append(check("immutable_and_owner_triggers",
                                REQUIRED_TRIGGERS.issubset(enabled),
                                "finance_security_trigger_missing_or_disabled"))
            return checks
    except Exception:
        # SQLAlchemy errors often include URLs with credentials: never echo them.
        return [check("finance_schema", False, "database_unreachable_or_audit_failed")]
    finally:
        if engine is not None:
            engine.dispose()


def provider_checks(env: dict[str, str]) -> list[dict]:
    """Read-only connected account capabilities; no Stripe POST requests."""
    account = env.get("STRIPE_TEST_MERCHANT_ACCOUNT_ID", "").strip()
    if not re.fullmatch(r"acct_[A-Za-z0-9]{8,64}", account):
        return [check("test_merchant", False, "test_merchant_account_missing")]
    try:
        sys.path.insert(0, str(ROOT / "backend" / "src"))
        from demo_stripe_provider import account_ready
        ready = account_ready(account)
    except Exception:
        ready = False
    return [check("test_merchant_provider_capabilities", ready,
                  "test_merchant_not_ready_or_unreachable")]


def webhook_checks(env: dict[str, str]) -> list[dict]:
    """Read-only check of the exact isolated Connect destination and subscriptions."""
    try:
        origin = urlparse(env.get("STRIPE_TEST_API_ORIGIN", "").strip())
        if (origin.scheme != "https" or not origin.hostname or origin.username or origin.password
                or origin.query or origin.fragment or origin.path not in {"", "/"}
                or origin.port not in {None,443}
                or origin.hostname in {"tickettreat.eu", "www.tickettreat.eu", "localhost"}):
            return [check("test_webhook", False, "isolated_test_api_origin_required")]
        if not re.fullmatch(r"[a-z0-9][a-z0-9.-]*",origin.hostname):
            return [check("test_webhook", False, "isolated_test_api_origin_required")]
        target = origin.geturl().rstrip("/") + "/demo/stripe/connect/webhook"
        key = env.get("STRIPE_TEST_SECRET_KEY","").strip()
        if not key.startswith(("sk_test_","rk_test_")):
            return [check("test_webhook",False,"test_secret_missing_or_wrong_mode")]
        import requests
        response = requests.get("https://api.stripe.com/v1/webhook_endpoints",
                               params={"limit":100},headers={"Authorization":"Bearer "+key},timeout=10)
        response.raise_for_status()
        payload = response.json()
        rows = [r for r in payload["data"] if r.get("url")==target]
        valid = (payload.get("has_more") is False and len(rows)==1
                 and rows[0].get("livemode") is False and rows[0].get("status")=="enabled"
                 and bool(rows[0].get("application"))
                 and REQUIRED_CONNECT_EVENTS.issubset(set(rows[0].get("enabled_events") or [])))
        return [check("test_webhook",bool(valid),"test_connect_webhook_missing_or_incomplete")]
    except Exception:
        return [check("test_webhook",False,"test_webhook_audit_failed")]


def evaluate(env: dict[str, str], *, check_db: bool = False,
             check_provider: bool = False, check_webhook: bool = False) -> dict:
    checks = config_checks(env)
    config_ready = all(item["status"] == "pass" for item in checks)
    if check_db and config_ready:
        checks.extend(schema_checks(env["DATABASE_URL"]))
    else:
        checks.append({"name": "finance_schema", "status": "not_checked",
                       "reason": "config_failed" if not config_ready else "use_check_db"})
    if check_provider and config_ready:
        checks.extend(provider_checks(env))
    else:
        checks.append({"name": "test_merchant", "status": "not_checked",
                       "reason": "config_failed" if not config_ready else "use_check_provider"})
    if check_webhook and config_ready:
        checks.extend(webhook_checks(env))
    else:
        checks.append({"name":"test_webhook","status":"not_checked",
                       "reason":"config_failed" if not config_ready else "use_check_webhook"})
    checks.append({"name": "backup_restore_and_end_to_end", "status": "manual_required",
                   "reason": "restore_frontend_kyc_webhook_and_3ds_not_machine_verified"})
    return {"config_ready": config_ready,
            "automated_checks_passed": all(c["status"] == "pass" for c in checks[:-1]),
            "test_payment_end_to_end_passed": False,
            "checks": checks}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check-db", action="store_true", help="read-only PostgreSQL catalog audit")
    parser.add_argument("--check-provider", action="store_true", help="read-only test merchant KYC/capability GET")
    parser.add_argument("--check-webhook", action="store_true", help="read-only test Connect webhook subscription audit")
    args = parser.parse_args()
    report = evaluate(dict(os.environ), check_db=args.check_db, check_provider=args.check_provider, check_webhook=args.check_webhook)
    print(json.dumps(report, sort_keys=True, indent=2))
    raise SystemExit(0 if report["automated_checks_passed"] else 2)
