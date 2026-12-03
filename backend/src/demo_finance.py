"""Organization-scoped financial evidence and electronic-agreement foundation.

No payment can be created, marked paid, or invoiced by these endpoints.
Ledger entries are reserved for verified provider reconciliation in a later,
separately reviewed integration. Historical tickets are NOT sales.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import hmac
import logging
import os
import re
from datetime import date, datetime, timedelta, timezone
from typing import Literal
from zoneinfo import ZoneInfo

from fastapi import Depends, Header, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import (BigInteger, Boolean, CheckConstraint, Column, Date, DateTime,
                        ForeignKey, Integer, LargeBinary, String, Text, UniqueConstraint, text)
from sqlalchemy.orm import Session

from db.base import Base
from demo_econtracts import (ContractSigningApproval, ContractEvidence, DECLARATION, active_release, approved_release,
    approved_identity, canonical, digest as evidence_digest, evidence_valid, bound_evidence,
    delivery_enabled, queue_contract_copy, current_seal_key_id, seal_for, make_pdf, operator_matches)

PRAGUE = ZoneInfo("Europe/Prague")
LOG = logging.getLogger("tickettreat.finance")
ENTRY_TYPES = {"sale", "refund", "stripe_fee", "payout", "dispute_fee"}
FINANCE_UNLOCK_MINUTES = 15


class OrganizerFinanceProfile(Base):
    __tablename__ = "tt_organizer_finance_profiles"
    owner_account_id = Column(Integer, ForeignKey("demo_web_accounts.id"), primary_key=True)
    legal_name = Column(String(255), nullable=True)
    ico = Column(String(16), nullable=True)
    dic = Column(String(32), nullable=True)
    vat_status = Column(String(20), nullable=False, default="unverified")
    stripe_account_id = Column(String(100), nullable=True, unique=True)
    charges_enabled = Column(Boolean, nullable=False, default=False)
    payouts_enabled = Column(Boolean, nullable=False, default=False)
    verified_at = Column(DateTime(timezone=True), nullable=True)
    verified_payout_sha256 = Column(String(64), nullable=True)
    __table_args__ = (CheckConstraint(
        "vat_status IN ('unverified', 'non_payer', 'payer', 'exempt')",
        name="ck_finance_vat_status"),)


class StripeAccountProvision(Base):
    """Immutable merchant identity snapshot for safe external idempotent retries."""
    __tablename__ = "tt_stripe_account_provisions"
    owner_account_id = Column(Integer, ForeignKey("demo_web_accounts.id"), primary_key=True)
    country = Column(String(2), nullable=False)
    dashboard = Column(String(20), nullable=False)
    entity_type = Column(String(20), nullable=False)
    contact_email = Column(String(255), nullable=False)
    display_name = Column(String(255), nullable=False)
    account_id = Column(String(100), nullable=True, unique=True)
    created_at = Column(DateTime(timezone=True), nullable=False,
                        default=lambda: datetime.now(timezone.utc))
    __table_args__ = (CheckConstraint("country = 'CZ'", name="ck_stripe_provision_country"),
                      CheckConstraint("dashboard IN ('full','express')", name="ck_stripe_provision_dashboard"),
                      CheckConstraint("entity_type IN ('individual','company')",
                                      name="ck_stripe_provision_entity_type"))


class OrganizerFinanceAudit(Base):
    __tablename__ = "tt_finance_profile_audit"
    id = Column(BigInteger, primary_key=True, autoincrement=True)
    owner_account_id = Column(Integer, nullable=False)
    actor_account_id = Column(Integer, nullable=False)
    action = Column(String(30), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False,
                        default=lambda: datetime.now(timezone.utc))


class FinanceSessionGrant(Base):
    """Short, session-bound finance unlock. A ban/revoked web token still wins."""
    __tablename__ = "tt_finance_session_grants"
    session_hash = Column(String(64), primary_key=True)
    account_id = Column(Integer, ForeignKey("demo_web_accounts.id", ondelete="CASCADE"),
                        nullable=False, index=True)
    granted_at = Column(DateTime(timezone=True), nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    __table_args__ = (CheckConstraint("expires_at > granted_at", name="ck_finance_session_grant_expiry"),)


class FinanceAccessAudit(Base):
    """Append-only, minimal evidence. No emails, raw IPs, TOTP or bearer tokens."""
    __tablename__ = "tt_finance_access_audit"
    id = Column(BigInteger, primary_key=True, autoincrement=True)
    owner_account_id = Column(Integer, nullable=False)
    actor_account_id = Column(Integer, nullable=False)
    action = Column(String(32), nullable=False)
    request_id = Column(String(32), nullable=True)
    ip_fingerprint = Column(String(64), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False,
                        default=lambda: datetime.now(timezone.utc))
    __table_args__ = (CheckConstraint("length(action) > 0", name="ck_finance_access_audit_action"),)


class FinanceLedgerEntry(Base):
    """Provider-only append-only evidence, never a writable organizer API."""
    __tablename__ = "tt_finance_ledger"
    id = Column(BigInteger, primary_key=True, autoincrement=True)
    owner_account_id = Column(Integer, ForeignKey("demo_web_accounts.id"), nullable=False, index=True)
    event_id = Column(Integer, ForeignKey("events.id"), nullable=True)
    category = Column(String(20), nullable=False)
    amount_minor = Column(BigInteger, nullable=False)
    currency = Column(String(3), nullable=False)
    source = Column(String(20), nullable=False)
    source_key = Column(String(200), nullable=False)
    order_reference = Column(String(120), nullable=True)
    # A verified document/tax provider, not a guessed VAT rate, sets this.
    verified_tax_minor = Column(BigInteger, nullable=True)
    occurred_at = Column(DateTime(timezone=True), nullable=False)
    recorded_at = Column(DateTime(timezone=True), nullable=False,
                         default=lambda: datetime.now(timezone.utc))
    __table_args__ = (
        UniqueConstraint("source", "source_key", name="uq_finance_provider_event"),
        CheckConstraint("category IN ('sale','refund','stripe_fee','payout','dispute_fee')",
                        name="ck_finance_category"),
        CheckConstraint("currency IN ('CZK','EUR')", name="ck_finance_currency"),
        CheckConstraint("amount_minor <> 0", name="ck_finance_nonzero"),
    )


class StripeBalanceEvidence(Base):
    """Immutable provider facts, distinct from ticket revenue or bank receipts."""
    __tablename__ = "tt_stripe_balance_evidence"
    stripe_txn_id = Column(String(120), primary_key=True)
    owner_account_id = Column(Integer, ForeignKey("demo_web_accounts.id"), nullable=False, index=True)
    connected_account = Column(String(100), nullable=False)
    category = Column(String(60), nullable=False)
    source_reference = Column(String(120), nullable=True)
    amount_minor = Column(BigInteger, nullable=False)
    fee_minor = Column(BigInteger, nullable=False)
    net_minor = Column(BigInteger, nullable=False)
    currency = Column(String(3), nullable=False)
    occurred_at = Column(DateTime(timezone=True), nullable=False)
    recorded_at = Column(DateTime(timezone=True), nullable=False,
                         default=lambda: datetime.now(timezone.utc))
    __table_args__ = (CheckConstraint("currency IN ('CZK','EUR')",
                                     name="ck_stripe_balance_evidence_currency"),
                      CheckConstraint("net_minor = amount_minor - fee_minor",
                                     name="ck_stripe_balance_evidence_net"))


class StripeReconciliationRun(Base):
    __tablename__ = "tt_stripe_reconciliation_runs"
    id = Column(BigInteger, primary_key=True, autoincrement=True)
    owner_account_id = Column(Integer, ForeignKey("demo_web_accounts.id"), nullable=False, index=True)
    connected_account = Column(String(100), nullable=False)
    period = Column(String(7), nullable=False)
    currency = Column(String(3), nullable=False)
    provider_complete = Column(Boolean, nullable=False)
    transaction_count = Column(Integer, nullable=False)
    provider_charge_minor = Column(BigInteger, nullable=False)
    provider_refund_minor = Column(BigInteger, nullable=False)
    provider_fee_minor = Column(BigInteger, nullable=False)
    provider_payout_outflow_minor = Column(BigInteger, nullable=False)
    provider_balance_net_minor = Column(BigInteger, nullable=False)
    payout_status_complete = Column(Boolean, nullable=False)
    payout_stripe_paid_minor = Column(BigInteger, nullable=False)
    payout_in_flight_minor = Column(BigInteger, nullable=False)
    payout_failed_minor = Column(BigInteger, nullable=False)
    ledger_sales_minor = Column(BigInteger, nullable=False)
    ledger_refunds_minor = Column(BigInteger, nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False,
                        default=lambda: datetime.now(timezone.utc))


class FinanceDocument(Base):
    """Immutable document identity; issuing a tax invoice is a separate workflow."""
    __tablename__ = "tt_finance_documents"
    id = Column(BigInteger, primary_key=True, autoincrement=True)
    owner_account_id = Column(Integer, ForeignKey("demo_web_accounts.id"), nullable=False, index=True)
    kind = Column(String(30), nullable=False)
    document_number = Column(String(80), nullable=False)
    sha256 = Column(String(64), nullable=False)
    storage_key = Column(String(300), nullable=False)
    issued_at = Column(DateTime(timezone=True), nullable=False)
    __table_args__ = (UniqueConstraint("owner_account_id", "document_number",
                                      name="uq_finance_document_number"),)


class FinanceDocumentPayload(Base):
    """Immutable private PDF snapshot. The original bytes, not a rerender, are evidence.

    Separate from the listing ORM model so listing never accidentally loads PDFs.
    PostgreSQL backups must retain this table for the document retention period.
    """
    __tablename__ = "tt_finance_document_payloads"
    document_id = Column(BigInteger, ForeignKey("tt_finance_documents.id"), primary_key=True)
    owner_account_id = Column(Integer, ForeignKey("demo_web_accounts.id"), nullable=False, index=True)
    source_key = Column(String(200), nullable=False)
    snapshot_json = Column(Text, nullable=False)
    pdf_bytes = Column(LargeBinary, nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False,
                        default=lambda: datetime.now(timezone.utc))
    __table_args__ = (UniqueConstraint("owner_account_id", "source_key",
                                      name="uq_finance_document_source"),
                      CheckConstraint("length(pdf_bytes) > 0",
                                      name="ck_finance_pdf_not_empty"),)


EXPENSE_CATEGORIES = {"venue", "staff", "equipment", "marketing", "travel", "services", "other"}


class OrganizerExpenseEntry(Base):
    """Owner-entered cost evidence, separate from verified Stripe payments/taxes.

    Corrections are new negative reversals. No application UPDATE/DELETE exists.
    """
    __tablename__ = "tt_finance_expense_entries"
    id = Column(BigInteger, primary_key=True, autoincrement=True)
    owner_account_id = Column(Integer, ForeignKey("demo_web_accounts.id"), nullable=False, index=True)
    actor_account_id = Column(Integer, ForeignKey("demo_web_accounts.id"), nullable=False)
    event_id = Column(Integer, ForeignKey("events.id"), nullable=True)
    entry_type = Column(String(12), nullable=False)
    reverses_entry_id = Column(BigInteger, ForeignKey("tt_finance_expense_entries.id"),
                              nullable=True, unique=True)
    category = Column(String(24), nullable=False)
    amount_minor = Column(BigInteger, nullable=False)
    currency = Column(String(3), nullable=False)
    expense_date = Column(Date, nullable=False)
    supplier = Column(String(160), nullable=True)
    reference = Column(String(120), nullable=True)
    note = Column(String(400), nullable=True)
    recorded_at = Column(DateTime(timezone=True), nullable=False,
                         default=lambda: datetime.now(timezone.utc))
    __table_args__ = (
        CheckConstraint("category IN ('venue','staff','equipment','marketing','travel','services','other')",
                        name="ck_finance_expense_category"),
        CheckConstraint("currency IN ('CZK','EUR')", name="ck_finance_expense_currency"),
        CheckConstraint("(entry_type='expense' AND amount_minor>0 AND reverses_entry_id IS NULL) "
                        "OR (entry_type='reversal' AND amount_minor<0 AND reverses_entry_id IS NOT NULL)",
                        name="ck_finance_expense_signed_entry"),
    )


class OrganizerContractVersion(Base):
    __tablename__ = "tt_organizer_contract_versions"
    id = Column(Integer, primary_key=True, autoincrement=True)
    version = Column(String(40), nullable=False)
    language = Column(String(2), nullable=False)
    body = Column(Text, nullable=False)
    sha256 = Column(String(64), nullable=False)
    # Legal review and explicit publication are outside the application rollout.
    status = Column(String(16), nullable=False, default="draft")
    published_at = Column(DateTime(timezone=True), nullable=True)
    __table_args__ = (
        UniqueConstraint("version", "language", name="uq_finance_contract_version"),
        CheckConstraint("status IN ('draft','published','retired')",
                        name="ck_finance_contract_status"),
        CheckConstraint("status <> 'published' OR published_at IS NOT NULL",
                        name="ck_finance_contract_publish_time"),
    )


class OrganizerContractAcceptance(Base):
    __tablename__ = "tt_organizer_contract_acceptances"
    id = Column(BigInteger, primary_key=True, autoincrement=True)
    owner_account_id = Column(Integer, ForeignKey("demo_web_accounts.id"), nullable=False)
    signer_account_id = Column(Integer, ForeignKey("demo_web_accounts.id"), nullable=False)
    contract_id = Column(Integer, ForeignKey("tt_organizer_contract_versions.id"), nullable=False)
    contract_sha256 = Column(String(64), nullable=False)
    # Explicit website acknowledgement, NOT a qualified eIDAS signature.
    signature_method = Column(String(24), nullable=False, default="web_mfa_ack")
    accepted_at = Column(DateTime(timezone=True), nullable=False)
    __table_args__ = (UniqueConstraint("owner_account_id", "contract_id",
                                      name="uq_finance_contract_acceptance"),)


def contract_digest(body: str) -> str:
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


def valid_czech_ico(value: str) -> bool:
    """Offline Czech IČO checksum; registry and signatory checks remain separate."""
    if not re.fullmatch(r"[0-9]{8}", value):
        return False
    digits = [int(part) for part in value]
    remainder = sum(digit * weight for digit, weight in zip(digits[:7], range(8, 1, -1))) % 11
    expected = 1 if remainder == 0 else 0 if remainder == 1 else 11 - remainder
    return digits[-1] == expected


def month_bounds(value: str | None) -> tuple[str, datetime, datetime]:
    if value is None:
        value = datetime.now(PRAGUE).strftime("%Y-%m")
    if not re.fullmatch(r"\d{4}-(?:0[1-9]|1[0-2])", value):
        raise HTTPException(422, "invalid_finance_month")
    year, month = (int(part) for part in value.split("-"))
    if year < 2026 or year > 2100:
        raise HTTPException(422, "invalid_finance_month")
    first = datetime(year, month, 1, tzinfo=PRAGUE)
    next_month = datetime(year+1, 1, 1, tzinfo=PRAGUE) if month == 12 else datetime(year, month+1, 1, tzinfo=PRAGUE)
    return value, first.astimezone(timezone.utc), next_month.astimezone(timezone.utc)


def totals(entries: list[FinanceLedgerEntry]) -> dict:
    """Gross, processor fees and payouts are separate financial concepts."""
    sales = sum(int(e.amount_minor) for e in entries if e.category == "sale")
    refunds = -sum(int(e.amount_minor) for e in entries if e.category == "refund")
    fees = -sum(int(e.amount_minor) for e in entries if e.category in {"stripe_fee", "dispute_fee"})
    payouts = -sum(int(e.amount_minor) for e in entries if e.category == "payout")
    taxable = [e for e in entries if e.category in {"sale", "refund"}]
    tax_complete = bool(taxable) and all(e.verified_tax_minor is not None for e in taxable)
    tax = sum(int(e.verified_tax_minor) for e in taxable) if tax_complete else None
    return {
        "gross_sales_minor": sales,
        "refunds_minor": refunds,
        "stripe_fees_minor": fees,
        "payouts_minor": payouts,
        "net_after_processing_minor": sales-refunds-fees,
        "verified_tax_minor": tax,
        "net_after_verified_tax_minor": sales-refunds-fees-tax if tax is not None else None,
        "platform_fee_minor": 0,
        "entry_count": len(entries),
        "tax_is_complete": tax_complete,
    }


def event_totals(entries: list[FinanceLedgerEntry]) -> list[dict]:
    """Event-level provider evidence without reallocating account-wide payouts."""
    grouped: dict[int, list[FinanceLedgerEntry]] = {}
    for entry in entries:
        if entry.event_id is not None:
            grouped.setdefault(entry.event_id, []).append(entry)
    return [{"event_id": event_id, "summary": totals(grouped[event_id])}
            for event_id in sorted(grouped)]


class AcceptContract(BaseModel):
    model_config = ConfigDict(extra="forbid")
    contract_id: int = Field(gt=0)
    digest: str = Field(pattern=r"^[a-f0-9]{64}$")
    confirm_authority: Literal[True]
    confirm_terms: Literal[True]
    approval_id: int = Field(gt=0)
    mfa_code: str = Field(pattern=r"^[0-9]{6}$", repr=False)


class ReviewContractSigner(BaseModel):
    model_config = ConfigDict(extra="forbid")
    owner_account_id: int = Field(gt=0)
    expected_ico: str = Field(pattern=r"^[0-9]{8}$")
    expected_signer_name: str = Field(min_length=2, max_length=200)
    version: str = Field(min_length=1, max_length=40)
    cs_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    en_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    seller_address: str = Field(min_length=3, max_length=500)
    authority_reference: str = Field(min_length=3, max_length=500)
    operator_offer_reference: str = Field(min_length=3, max_length=500)
    material_terms_cs: str = Field(min_length=3, max_length=4000)
    material_terms_en: str = Field(min_length=3, max_length=4000)
    confirm_review: Literal[True]
    mfa_code: str = Field(pattern=r"^[0-9]{6}$", repr=False)


class RevokeContractSigner(BaseModel):
    model_config = ConfigDict(extra="forbid")
    owner_account_id: int = Field(gt=0)
    version: str = Field(min_length=1, max_length=40)
    confirm_revocation: Literal[True]
    mfa_code: str = Field(pattern=r"^[0-9]{6}$", repr=False)


class UpdateFinanceProfile(BaseModel):
    model_config = ConfigDict(extra="forbid")
    legal_name: str = Field(min_length=2, max_length=255)
    ico: str = Field(pattern=r"^\d{8}$")
    dic: str | None = Field(default=None, max_length=32)
    vat_status: str = Field(pattern=r"^(non_payer|payer|exempt)$")
    mfa_code: str = Field(pattern=r"^[0-9]{6}$", repr=False)

    @field_validator("ico")
    @classmethod
    def ico_checksum(cls, value: str) -> str:
        if not valid_czech_ico(value):
            raise ValueError("invalid_czech_ico_checksum")
        return value


class FinanceMFAProof(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mfa_code: str = Field(pattern=r"^[0-9]{6}$", repr=False)


class PilotSellerReview(FinanceMFAProof):
    owner_account_id: int = Field(gt=0)
    expected_ico: str = Field(pattern=r"^[0-9]{8}$")
    expected_connected_account: str = Field(pattern=r"^acct_[A-Za-z0-9]{8,64}$")
    confirm_review: bool = Field(strict=True)


class StripeMerchantSetup(FinanceMFAProof):
    model_config = ConfigDict(extra="forbid")
    country: Literal["CZ"]
    entity_type: Literal["individual", "company"]
    dashboard: Literal["full"]


class FinanceExportRequest(FinanceMFAProof):
    organization_id: int | None = Field(default=None, gt=0)
    month: str | None = None
    currency: str = "CZK"


class StripeStatementRefresh(FinanceMFAProof):
    month: str = Field(pattern=r"^\d{4}-(?:0[1-9]|1[0-2])$")
    currency: Literal["CZK", "EUR"] = "CZK"


class FinanceAccountingExport(FinanceMFAProof):
    month: str | None = None
    currency: Literal["CZK", "EUR"] = "CZK"


class GenerateAccountingPacket(FinanceMFAProof):
    month: str = Field(pattern=r"^\d{4}-(?:0[1-9]|1[0-2])$")
    currency: Literal["CZK", "EUR"] = "CZK"


class CreateExpense(FinanceMFAProof):
    expense_date: date
    category: Literal["venue", "staff", "equipment", "marketing", "travel", "services", "other"]
    amount_minor: int = Field(gt=0, le=1_000_000_000_000)
    currency: Literal["CZK", "EUR"]
    event_id: int | None = Field(default=None, gt=0)
    supplier: str | None = Field(default=None, max_length=160)
    reference: str | None = Field(default=None, max_length=120)
    note: str | None = Field(default=None, max_length=400)

    @field_validator("expense_date")
    @classmethod
    def expense_date_in_supported_period(cls, value: date) -> date:
        if value < date(2026, 1, 1) or value > datetime.now(PRAGUE).date():
            raise ValueError("invalid_expense_date")
        return value


class ReverseExpense(FinanceMFAProof):
    reason: str = Field(min_length=4, max_length=400)


class ExportExpenses(FinanceMFAProof):
    organization_id: int | None = Field(default=None, gt=0)
    month: str | None = None
    currency: Literal["CZK", "EUR"] = "CZK"


def trusted_ip_fingerprint(request: Request) -> str | None:
    """Correlate suspect source IPs without persisting raw IP or a reversible hash.

    A missing HMAC key intentionally omits this optional field. Uses the signed
    gateway address or peer, never attacker-supplied forwarding headers.
    """
    from demo_client_ip import source_ip
    key = os.getenv("FINANCE_AUDIT_HMAC_KEY", "")
    if len(key) < 32:
        key = os.getenv("TICKETTREAT_GATEWAY_IP_SECRET", "")
    address = source_ip(request)
    if len(key) < 32 or address == "unknown":
        return None
    return hmac.new(key.encode("utf-8"), ("finance-audit-ip-v1:" + address).encode("utf-8"),
                    hashlib.sha256).hexdigest()


def finance_csv_reference(raw: str | None) -> str:
    """Provider-supplied order labels always enter spreadsheets as text."""
    return "'" + (raw or "").replace("\r", " ").replace("\n", " ") if raw else ""


def persist_stripe_statement(db, *, owner: int, connected_account: str, period: str,
                             currency: str, evidence: list[dict], complete: bool,
                             payouts: list[dict], payout_complete: bool):
    """Common append-only evidence writer for interactive and scheduled reads."""
    from demo_stripe_reconciliation import payout_totals, statement_totals
    if currency not in {"CZK","EUR"}:
        raise HTTPException(422,"invalid_finance_currency")
    # Serialize evidence insertion for this seller. Idempotent SQLite unit
    # tests don't exercise this PostgreSQL concurrency guarantee.
    if db.get_bind().dialect.name == "postgresql":
        db.execute(text("SELECT pg_advisory_xact_lock(:lock_id)"),
                   {"lock_id": 9_100_000_000 + owner})
    # Existing evidence is immutable; mismatched owner/account/amount is a
    # security incident, never an opportunity to overwrite the old record.
    for value in evidence:
        existing = db.get(StripeBalanceEvidence, value["stripe_txn_id"])
        fields = ("category", "source_reference", "amount_minor", "fee_minor",
                  "net_minor", "currency", "occurred_at")
        if existing:
            if (existing.owner_account_id != owner or
                    existing.connected_account != connected_account or
                    any((getattr(existing, field).replace(tzinfo=timezone.utc)
                         if field == "occurred_at" and getattr(existing, field).tzinfo is None
                         else getattr(existing, field)) != value[field] for field in fields)):
                LOG.error("stripe_statement_evidence_conflict owner=%s", owner)
                raise HTTPException(409, "stripe_statement_evidence_conflict")
        else:
            db.add(StripeBalanceEvidence(owner_account_id=owner,
                connected_account=connected_account, **value))
    _, begin, end = month_bounds(period)
    ledger = db.query(FinanceLedgerEntry).filter(
        FinanceLedgerEntry.owner_account_id==owner, FinanceLedgerEntry.currency==currency,
        FinanceLedgerEntry.occurred_at>=begin, FinanceLedgerEntry.occurred_at<end,
    ).limit(10001).all()
    if len(ledger) > 10000:
        raise HTTPException(409, "finance_month_requires_reconciliation")
    provider = statement_totals(evidence, currency)
    recorded = totals(ledger)
    run = StripeReconciliationRun(
        owner_account_id=owner, connected_account=connected_account,
        period=period, currency=currency, provider_complete=complete,
        ledger_sales_minor=recorded["gross_sales_minor"],
        ledger_refunds_minor=recorded["refunds_minor"], **provider,
        **(payout_totals(payouts, currency) |
           {"payout_status_complete": payout_complete}))
    db.add(run)
    return run


def install_finance_api(app, get_db):
    @app.on_event("startup")
    def seed_demo_qa_organizer_on_startup():
        # Isolated project+environment guard and explicit feature switch are
        # both enforced by the fixture. No production/staging-wide seeding.
        from db.session import SessionLocal
        from demo_qa_organizer import seed_qa_organizer
        seed_qa_organizer(SessionLocal)

    from demo_roles import account_lookup, role_for
    from demo_organizer_teams import valid_owner
    from demo_qa_access import qa_relaxed_auth
    from demo_accounts import token_hash
    from demo_auth_security import guard_rate, record_rate
    from demo_mfa import (MFAFactor, MFASession, cipher, match_counter,
                          session_for, utc)
    from cryptography.fernet import InvalidToken

    def session_hash(authorization: str | None) -> str:
        if not authorization or not authorization.startswith("Bearer "):
            raise HTTPException(401, "login_required")
        return token_hash(authorization[7:].strip())

    def finance_identity(response: Response,
                         authorization: str | None = Header(default=None),
                         db: Session = Depends(get_db)):
        response.headers["Cache-Control"] = "private, no-store"
        response.headers["Pragma"] = "no-cache"
        response.headers["X-Robots-Tag"] = "noindex, nofollow"
        account = account_lookup(db, authorization)
        if role_for(db, account) not in {"organizer", "global_admin"}:
            raise HTTPException(403, "finance_owner_required")
        # Only the exact isolated QA project/environment may waive MFA; all
        # production and other staging environments retain this guard.
        authenticated, session = session_for(db, authorization)
        if authenticated.id != account.id:
            raise HTTPException(401, "invalid_session")
        if not qa_relaxed_auth():
            factor = db.get(MFAFactor, account.id)
            if not factor or factor.enabled_at is None:
                raise HTTPException(403, "mfa_enrollment_required")
            assertion = db.get(MFASession, session.token_hash)
            if not assertion or assertion.account_id != account.id or utc(assertion.verified_until) <= datetime.now(timezone.utc):
                raise HTTPException(403, "mfa_challenge_required")
        guard_rate(db, "finance_all", str(account.id), 300, 3600)
        record_rate(db, "finance_all", str(account.id), 3600)
        return account

    def signed_in(authorization: str | None = Header(default=None),
                  account=Depends(finance_identity),
                  db: Session = Depends(get_db)):
        if qa_relaxed_auth():
            return account
        grant = db.get(FinanceSessionGrant, session_hash(authorization))
        if not grant or grant.account_id != account.id or utc(grant.expires_at) <= datetime.now(timezone.utc):
            raise HTTPException(403, "finance_unlock_required")
        return account

    def sensitive_otp(db: Session, account_id: int, code: str) -> None:
        if qa_relaxed_auth():
            return
        # A fresh, single-use TOTP for each sensitive operation. Reuse within
        # the same 30-second MFA step is rejected, including across endpoints.
        guard_rate(db, "finance_otp", str(account_id), 8, 900)
        record_rate(db, "finance_otp", str(account_id), 900)
        factor = db.query(MFAFactor).filter(MFAFactor.account_id == account_id).with_for_update().first()
        if not factor or not factor.enabled_at:
            raise HTTPException(403, "mfa_enrollment_required")
        try:
            secret = cipher().decrypt(factor.encrypted_secret)
        except InvalidToken:
            raise HTTPException(503, "mfa_key_decryption_failed") from None
        counter = match_counter(secret, code, after=factor.last_counter if factor.last_counter is not None else -1)
        if counter is None:
            raise HTTPException(401, "invalid_mfa_code")
        factor.last_counter = counter

    def access_audit(db: Session, request: Request, actor_id: int, owner_id: int, action: str) -> None:
        db.add(FinanceAccessAudit(
            owner_account_id=owner_id, actor_account_id=actor_id, action=action,
            request_id=getattr(request.state, "incident_request_id", None),
            ip_fingerprint=trusted_ip_fingerprint(request),
        ))
        db.commit()

    @app.get("/demo/manage/finance/status")
    def finance_status(authorization: str | None = Header(default=None),
                       account=Depends(finance_identity),
                       db: Session = Depends(get_db)):
        if qa_relaxed_auth():
            return {"unlocked": True, "expires_at": None,
                    "unlock_minutes": 0, "qa_relaxed_auth": True}
        grant = db.get(FinanceSessionGrant, session_hash(authorization))
        unlocked = bool(grant and grant.account_id == account.id and
                        utc(grant.expires_at) > datetime.now(timezone.utc))
        return {"unlocked": unlocked, "expires_at": grant.expires_at.isoformat() if unlocked else None,
                "unlock_minutes": FINANCE_UNLOCK_MINUTES}

    @app.post("/demo/manage/finance/unlock")
    def finance_unlock(payload: FinanceMFAProof, request: Request,
                       authorization: str | None = Header(default=None),
                       account=Depends(finance_identity),
                       db: Session = Depends(get_db)):
        sensitive_otp(db, account.id, payload.mfa_code)
        now = datetime.now(timezone.utc)
        key = session_hash(authorization)
        grant = db.get(FinanceSessionGrant, key)
        if grant is None:
            grant = FinanceSessionGrant(session_hash=key, account_id=account.id,
                                        granted_at=now, expires_at=now+timedelta(minutes=FINANCE_UNLOCK_MINUTES))
            db.add(grant)
        else:
            grant.account_id = account.id
            grant.granted_at = now
            grant.expires_at = now+timedelta(minutes=FINANCE_UNLOCK_MINUTES)
        access_audit(db, request, account.id, account.id, "finance_unlocked")
        return {"unlocked": True, "expires_at": grant.expires_at.isoformat()}

    def authorized_owner(db, account, requested: int | None) -> int:
        owner = requested if requested is not None else account.id
        if owner <= 0:
            raise HTTPException(422, "invalid_finance_organization")
        # Even a global admin must not browse another seller's financial data.
        # Cross-owner support requires a future, consented and dual-approved
        # workflow with a recorded purpose; admin privileges alone are not it.
        # Accepted team membership grants event management, not finance access.
        if owner != account.id or not valid_owner(db, account.id):
            raise HTTPException(403, "finance_owner_required")
        return owner

    def rows(db, owner: int, month: str, currency: str):
        if currency not in {"CZK", "EUR"}:
            raise HTTPException(422, "invalid_finance_currency")
        _, begin, end = month_bounds(month)
        return db.query(FinanceLedgerEntry).filter(
            FinanceLedgerEntry.owner_account_id == owner,
            FinanceLedgerEntry.currency == currency,
            FinanceLedgerEntry.occurred_at >= begin,
            FinanceLedgerEntry.occurred_at < end,
        ).order_by(FinanceLedgerEntry.occurred_at, FinanceLedgerEntry.id).limit(10001).all()

    def expense_rows(db, owner: int, month: str, currency: str):
        if currency not in {"CZK", "EUR"}:
            raise HTTPException(422, "invalid_finance_currency")
        _, start, end = month_bounds(month)
        result = db.query(OrganizerExpenseEntry).filter(
            OrganizerExpenseEntry.owner_account_id == owner,
            OrganizerExpenseEntry.currency == currency,
            OrganizerExpenseEntry.expense_date >= start.astimezone(PRAGUE).date(),
            OrganizerExpenseEntry.expense_date < end.astimezone(PRAGUE).date(),
        ).order_by(OrganizerExpenseEntry.expense_date, OrganizerExpenseEntry.id).limit(10001).all()
        if len(result) > 10000:
            raise HTTPException(409, "finance_month_requires_reconciliation")
        return result

    def expense_dict(item, reversed_ids: set[int] | None = None):
        return {"id": item.id, "event_id": item.event_id,
                "entry_type": item.entry_type, "reverses_entry_id": item.reverses_entry_id,
                "reversed": bool(reversed_ids and item.id in reversed_ids),
                "category": item.category, "amount_minor": item.amount_minor,
                "currency": item.currency, "expense_date": item.expense_date.isoformat(),
                "supplier": item.supplier, "reference": item.reference,
                "note": item.note, "recorded_at": item.recorded_at.isoformat()}

    def optional_text(value: str | None) -> str | None:
        return value.strip() or None if value is not None else None

    def entry_dict(item):
        return {"id": item.id, "event_id": item.event_id, "category": item.category,
                "amount_minor": item.amount_minor, "currency": item.currency,
                "order_reference": item.order_reference,
                "occurred_at": item.occurred_at.isoformat()}

    def profile_dict(row):
        return {"legal_name": row.legal_name if row else None,
                "ico": row.ico if row else None, "dic": row.dic if row else None,
                "vat_status": row.vat_status if row else "unverified",
                "verified": bool(row and row.verified_at),
                "stripe_connected": bool(row and row.stripe_account_id),
                "charges_enabled": bool(row and row.charges_enabled),
                "payouts_enabled": bool(row and row.payouts_enabled)}

    def stripe_statement_dict(row):
        if row is None:
            return {"available": False, "notice": "No Stripe statement imported; fees and payouts are not yet verified."}
        return {"available": True, "month": row.period, "currency": row.currency,
                "provider_complete": row.provider_complete,
                "transaction_count": row.transaction_count,
                "provider_charge_minor": row.provider_charge_minor,
                "provider_refund_minor": row.provider_refund_minor,
                "provider_fee_minor": row.provider_fee_minor,
                "provider_payout_outflow_minor": row.provider_payout_outflow_minor,
                "provider_balance_net_minor": row.provider_balance_net_minor,
                "payout_status_complete": row.payout_status_complete,
                "payout_stripe_paid_minor": row.payout_stripe_paid_minor,
                "payout_in_flight_minor": row.payout_in_flight_minor,
                "payout_failed_minor": row.payout_failed_minor,
                "ledger_sales_minor": row.ledger_sales_minor,
                "ledger_refunds_minor": row.ledger_refunds_minor,
                "gross_difference_minor": row.provider_charge_minor-row.ledger_sales_minor,
                "refund_difference_minor": row.provider_refund_minor-row.ledger_refunds_minor,
                "imported_at": row.created_at.isoformat(),
                "notice": "Stripe payout status 'paid' is not independent bank credit proof. "
                          "Differences can include non-TicketTreat sales or timing differences. "
                          "Not a VAT invoice or verified tax return."}

    def contract_for(db, language, lock=False):
        if language not in {"cs", "en"}:
            raise HTTPException(422, "invalid_contract_language")
        query = db.query(OrganizerContractVersion).filter(
            OrganizerContractVersion.language == language,
            OrganizerContractVersion.status == "published",
            OrganizerContractVersion.published_at.isnot(None),
            OrganizerContractVersion.published_at <= datetime.now(timezone.utc),
        ).order_by(OrganizerContractVersion.published_at.desc(),
                   OrganizerContractVersion.id.desc())
        return (query.populate_existing().with_for_update() if lock else query).first()

    @app.get("/demo/manage/finance/summary")
    def finance_summary(request: Request, organization_id: int | None = None, month: str | None = None,
                        currency: str = "CZK", account=Depends(signed_in),
                        db: Session = Depends(get_db)):
        owner = authorized_owner(db, account, organization_id)
        period, _, _ = month_bounds(month)
        ledger = rows(db, owner, period, currency)
        if len(ledger) > 10000:
            raise HTTPException(409, "finance_month_requires_reconciliation")
        profile = db.get(OrganizerFinanceProfile, owner)
        result = {"organization_id": owner, "month": period, "currency": currency,
                "stripe_connected": bool(profile and profile.stripe_account_id),
                "seller_verification": "verified" if profile and profile.verified_at else "pending",
                "vat_status": profile.vat_status if profile else "unverified",
                "summary": totals(ledger),
                 "by_event": event_totals(ledger),
                "notice": "Only verified provider entries are counted; legacy tickets are not sales. Not a tax return."}
        access_audit(db, request, account.id, owner, "summary_viewed")
        return result

    @app.get("/demo/manage/finance/accounting")
    def finance_accounting(request: Request, month: str | None = None,
                           currency: Literal["CZK", "EUR"] = "CZK",
                           account=Depends(signed_in), db: Session = Depends(get_db)):
        """Monthly operational result, NEVER an automatic tax deduction or return."""
        owner = authorized_owner(db, account, None)
        period, _, _ = month_bounds(month)
        ledger = rows(db, owner, period, currency)
        if len(ledger) > 10000:
            raise HTTPException(409, "finance_month_requires_reconciliation")
        expenses = expense_rows(db, owner, period, currency)
        provider = totals(ledger)
        recorded_costs = sum(int(e.amount_minor) for e in expenses)
        statement = db.query(StripeReconciliationRun).filter(
            StripeReconciliationRun.owner_account_id == owner,
            StripeReconciliationRun.period == period,
            StripeReconciliationRun.currency == currency,
        ).order_by(StripeReconciliationRun.created_at.desc(),
                   StripeReconciliationRun.id.desc()).first()
        matched = bool(statement and statement.provider_complete and
                       statement.provider_charge_minor == provider["gross_sales_minor"] and
                       statement.provider_refund_minor == provider["refunds_minor"])
        # Never label gross - manually typed expenses as profit if actual
        # processor fees have not been reconciled. Only a complete matched
        # provider statement can supply its fee sum for a provisional result.
        verified_fees = statement.provider_fee_minor if matched else None
        access_audit(db, request, account.id, owner, "accounting_viewed")
        return {"month": period, "currency": currency,
                "gross_sales_minor": provider["gross_sales_minor"],
                "refunds_minor": provider["refunds_minor"],
                "verified_ledger_fees_minor": provider["stripe_fees_minor"],
                "self_reported_expenses_minor": recorded_costs,
                "result_before_tax_minor": (provider["gross_sales_minor"] -
                    provider["refunds_minor"]-verified_fees-recorded_costs)
                    if verified_fees is not None else None,
                "sales_refunds_match_provider": matched,
                "verified_tax_minor": provider["verified_tax_minor"],
                "tax_is_complete": provider["tax_is_complete"],
                "stripe_statement": stripe_statement_dict(statement),
                "notice": "Operational overview only. Costs are self-reported, payment fees may be "
                          "unreconciled, VAT/income tax cannot be estimated as verified, "
                          "bank payouts do not represent profit."}

    @app.get("/demo/manage/finance/stripe-statement")
    def finance_stripe_statement(request: Request, month: str | None = None,
                                 currency: Literal["CZK", "EUR"] = "CZK",
                                 account=Depends(signed_in), db: Session = Depends(get_db)):
        owner = authorized_owner(db, account, None)
        period, _, _ = month_bounds(month)
        row = db.query(StripeReconciliationRun).filter(
            StripeReconciliationRun.owner_account_id == owner,
            StripeReconciliationRun.period == period,
            StripeReconciliationRun.currency == currency,
        ).order_by(StripeReconciliationRun.created_at.desc(),
                   StripeReconciliationRun.id.desc()).first()
        access_audit(db, request, account.id, owner, "stripe_statement_view")
        return stripe_statement_dict(row)

    @app.post("/demo/manage/finance/accounting/export")
    def finance_accounting_export(payload: FinanceAccountingExport, request: Request,
                                  account=Depends(signed_in), db: Session = Depends(get_db)):
        """Separately tagged sources in one accountant-ready, non-tax CSV."""
        owner = authorized_owner(db, account, None)
        guard_rate(db, "finance_accounting_export", str(owner), 12, 3600)
        record_rate(db, "finance_accounting_export", str(owner), 3600)
        sensitive_otp(db, owner, payload.mfa_code)
        period, begin, end = month_bounds(payload.month)
        ledger = rows(db, owner, period, payload.currency)
        expenses = expense_rows(db, owner, period, payload.currency)
        evidence = db.query(StripeBalanceEvidence).filter(
            StripeBalanceEvidence.owner_account_id == owner,
            StripeBalanceEvidence.currency == payload.currency,
            StripeBalanceEvidence.occurred_at >= begin,
            StripeBalanceEvidence.occurred_at < end,
        ).order_by(StripeBalanceEvidence.occurred_at,
                   StripeBalanceEvidence.stripe_txn_id).limit(10001).all()
        if len(ledger) > 10000 or len(evidence) > 10000:
            raise HTTPException(409, "finance_month_requires_reconciliation")
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(("origin", "date", "event_id", "kind", "amount_minor",
                         "fee_minor", "currency", "tax_verified_minor",
                         "reference", "verification"))
        for entry in ledger:
            writer.writerow(("verified_webhook", entry.occurred_at.isoformat(), entry.event_id,
                entry.category, entry.amount_minor, "", entry.currency,
                entry.verified_tax_minor if entry.verified_tax_minor is not None else "",
                finance_csv_reference(entry.order_reference), "stripe_event"))
        for entry in expenses:
            writer.writerow(("organizer_self_report", entry.expense_date.isoformat(), entry.event_id,
                entry.category, -entry.amount_minor, "", entry.currency, "",
                finance_csv_reference(entry.reference), "not_tax_verified"))
        for entry in evidence:
            writer.writerow(("stripe_balance_statement", entry.occurred_at.isoformat(), "",
                finance_csv_reference(entry.category), entry.amount_minor,
                entry.fee_minor, entry.currency, "",
                finance_csv_reference(entry.stripe_txn_id), "provider_read_only"))
        access_audit(db, request, account.id, owner, "accounting_csv_export")
        return {"filename": f"tickettreat-accounting-{owner}-{period}-{payload.currency}.csv",
                "csv": output.getvalue(), "tax_document": False,
                "notice": "Origins overlap. Do not total mixed source rows or treat as VAT invoices."}

    @app.post("/demo/manage/finance/stripe-statement/refresh")
    def finance_refresh_stripe_statement(payload: StripeStatementRefresh, request: Request,
                                         account=Depends(signed_in), db: Session = Depends(get_db)):
        """MFA-approved seller-scoped Stripe read; never alters money or tax fields."""
        from demo_stripe_reconciliation import fetch_balance_statement, fetch_payout_statement
        from demo_stripe_sandbox import StripeSandboxError
        owner = authorized_owner(db, account, None)
        profile = db.get(OrganizerFinanceProfile, owner)
        if not profile or not profile.verified_at or not profile.stripe_account_id:
            raise HTTPException(409, "stripe_seller_not_verified")
        from demo_stripe_provider import mode
        from demo_stripe_pilot import merchant_access_allowed
        if mode()=="live" and not merchant_access_allowed(owner,profile.ico,profile.legal_name,profile.stripe_account_id):
            raise HTTPException(403,"pilot_finance_not_allowed")
        period, begin, end = month_bounds(payload.month)
        guard_rate(db, "finance_stripe_statement", str(owner), 3, 3600)
        record_rate(db, "finance_stripe_statement", str(owner), 3600)
        sensitive_otp(db, owner, payload.mfa_code)
        try:
            evidence, complete = fetch_balance_statement(profile.stripe_account_id, begin, end)
            payouts, payout_complete = fetch_payout_statement(profile.stripe_account_id, begin, end)
        except StripeSandboxError:
            raise HTTPException(503, "stripe_statement_unavailable") from None
        run = persist_stripe_statement(db, owner=owner, connected_account=profile.stripe_account_id,
            period=period,currency=payload.currency,evidence=evidence,complete=complete,
            payouts=payouts,payout_complete=payout_complete)
        access_audit(db, request, account.id, owner, "stripe_statement_import")
        return stripe_statement_dict(run)

    @app.get("/demo/manage/finance/profile")
    def finance_profile(request: Request, account=Depends(signed_in), db: Session = Depends(get_db)):
        owner = authorized_owner(db, account, None)
        profile = db.get(OrganizerFinanceProfile, owner)
        result = profile_dict(profile)
        # Distinguish Stripe's live merchant verification from the separate
        # TicketTreat billing-document review. Only the isolated QA sandbox
        # performs an on-demand provider read, without storing or faking KYC.
        result["stripe_provider_ready"] = None
        if qa_relaxed_auth() and profile and profile.stripe_account_id:
            from demo_stripe_provider import account_ready
            result["stripe_provider_ready"] = account_ready(profile.stripe_account_id)
        access_audit(db, request, account.id, owner, "profile_viewed")
        return result

    @app.get("/demo/manage/finance/stripe-wallet-readiness")
    def stripe_wallet_readiness(request: Request, account=Depends(signed_in), db: Session=Depends(get_db)):
        from demo_stripe_wallets import wallet_domain_status
        from demo_stripe_provider import mode
        from demo_stripe_pilot import merchant_access_allowed
        from demo_stripe_sandbox import StripeSandboxError
        owner = authorized_owner(db, account, None)
        profile = db.get(OrganizerFinanceProfile, owner)
        if not profile or not profile.stripe_account_id:
            raise HTTPException(409,"stripe_seller_not_verified")
        guard_rate(db,"finance_wallet_readiness",str(owner),6,3600)
        record_rate(db,"finance_wallet_readiness",str(owner),3600)
        try:
            current=mode()
            if current=="live" and not merchant_access_allowed(owner,profile.ico,profile.legal_name,profile.stripe_account_id):
                raise HTTPException(403,"pilot_finance_not_allowed")
            # Operator reviews the canonical live domain; sandbox domain comes
            # from trusted deployment configuration, never a request parameter.
            domain="tickettreat.eu" if current=="live" else os.getenv("STRIPE_TEST_WALLET_DOMAIN","")
            result=wallet_domain_status(profile.stripe_account_id,domain)
        except StripeSandboxError:
            raise HTTPException(503,"stripe_wallet_status_unavailable") from None
        access_audit(db,request,account.id,owner,"stripe_wallet_readiness")
        return {"mode":current,"domain":domain,**result}

    @app.get("/demo/manage/finance/stripe-review")
    def stripe_review_queue(request: Request, organization_id: int | None = None,
                            account=Depends(signed_in), db: Session = Depends(get_db)):
        """MFA-protected exceptions: seller must inspect Stripe and resolve manually.

        This read-only API cannot invent a refund or override Stripe evidence.
        """
        from demo_stripe_payments import StripeCheckoutAttempt, aware
        owner = authorized_owner(db, account, organization_id)
        guard_rate(db, "finance_review", str(account.id), 90, 3600)
        record_rate(db, "finance_review", str(account.id), 3600)
        entries = db.query(StripeCheckoutAttempt).filter(
            StripeCheckoutAttempt.owner_account_id == owner,
            StripeCheckoutAttempt.status == "needs_review",
        ).order_by(StripeCheckoutAttempt.created_at.desc()).limit(200).all()
        result = {"items": [{"attempt_id": entry.attempt_id,
                              "event_id": entry.event_id,
                              "amount_minor": entry.amount_minor,
                              "currency": entry.currency,
                              "reason": entry.review_reason,
                              "created_at": aware(entry.created_at).isoformat()}
                             for entry in entries],
                  "notice": "Paid exceptions require provider reconciliation; never manually mark them as refunded."}
        access_audit(db, request, account.id, owner, "stripe_review_viewed")
        return result

    @app.post("/demo/manage/finance/stripe-connect", status_code=201)
    def stripe_connect_account(payload: StripeMerchantSetup, request: Request,
                               account=Depends(signed_in), db: Session = Depends(get_db)):
        """Seller-initiated Connect onboarding; KYC stays entirely with Stripe.

        Persist the exact request snapshot before contacting Stripe so retries
        after timeouts/crashes cannot create accounts with mismatched identities.
        This initial flow is deliberately restricted to Czech organizers.
        """
        from demo_stripe_provider import create_merchant_account, mode
        from demo_stripe_sandbox import StripeSandboxError
        from demo_account_recovery import VerifiedEmail

        owner = authorized_owner(db, account, None)
        guard_rate(db, "finance_connect_provision", str(owner), 6, 3600)
        record_rate(db, "finance_connect_provision", str(owner), 3600)
        if os.getenv("STRIPE_EMBEDDED_FINANCE_ENABLED", "false").lower() != "true":
            raise HTTPException(409, "stripe_finance_not_enabled")
        sensitive_otp(db, account.id, payload.mfa_code)
        profile = db.query(OrganizerFinanceProfile).filter(
            OrganizerFinanceProfile.owner_account_id == owner).with_for_update().first()
        if profile is None or not profile.legal_name or not profile.ico:
            raise HTTPException(409, "finance_profile_required")
        if profile.stripe_account_id:
            raise HTTPException(409, "stripe_already_connected")
        if (not account.email or "@" not in account.email or
                (db.get(VerifiedEmail, owner) is None and not qa_relaxed_auth())):
            raise HTTPException(409, "organizer_email_required")
        try:
            current_mode = mode()
            if current_mode == "disabled":
                raise StripeSandboxError("stripe_checkout_disabled")
            if current_mode == "live":
                from demo_stripe_pilot import onboarding_allowed
                if not onboarding_allowed(owner, profile.ico, profile.legal_name):
                    raise HTTPException(403, "pilot_onboarding_not_allowed")
        except StripeSandboxError:
            raise HTTPException(503, "stripe_finance_unavailable") from None
        intent = db.get(StripeAccountProvision, owner)
        if intent is None:
            intent = StripeAccountProvision(
                owner_account_id=owner, country=payload.country,
                entity_type=payload.entity_type, dashboard=payload.dashboard,
                contact_email=account.email.strip().lower(),
                display_name=profile.legal_name.strip())
            db.add(intent)
            db.commit()
        elif (intent.country != payload.country or intent.entity_type != payload.entity_type or
              intent.dashboard != payload.dashboard or intent.display_name != profile.legal_name.strip()):
            raise HTTPException(409, "stripe_provision_identity_immutable")
        else:
            # Retrying a previous provider call is still a sensitive action.
            sensitive_otp(db, account.id, payload.mfa_code)
            db.commit()
        try:
            provisioned = intent.account_id or create_merchant_account(
                country=intent.country, entity_type=intent.entity_type,
                email=intent.contact_email, name=intent.display_name, owner_id=owner,
                dashboard=intent.dashboard)
        except StripeSandboxError:
            raise HTTPException(503, "stripe_account_setup_retry_later") from None
        # Re-lock the owner after Stripe returns; first writer wins, retries
        # must attach the same provider account and never replace ownership.
        profile = db.query(OrganizerFinanceProfile).filter(
            OrganizerFinanceProfile.owner_account_id == owner).with_for_update().first()
        if profile is None or profile.legal_name.strip() != intent.display_name:
            raise HTTPException(409, "stripe_provision_identity_immutable")
        if profile.stripe_account_id and profile.stripe_account_id != provisioned:
            raise HTTPException(409, "stripe_account_race_detected")
        profile.stripe_account_id = provisioned
        intent.account_id = provisioned
        access_audit(db, request, account.id, owner, "stripe_account_requested")
        return {"connected": True, "onboarding_required": True}

    @app.post("/demo/manage/finance/stripe-embedded-session")
    def stripe_embedded_session(request: Request,
                                account=Depends(signed_in), db: Session = Depends(get_db)):
        """Create short-lived, seller-scoped Connect component access.

        The connected account ID comes ONLY from this authenticated owner's
        finance profile. The browser never supplies a target Stripe account.
        Stripe handles refunds/disputes through its own embedded components;
        this endpoint never gives the browser a platform API key.
        """
        import os
        from demo_stripe_provider import _request, mode, publishable_key
        from demo_stripe_sandbox import StripeSandboxError, _ACCOUNT

        owner = authorized_owner(db, account, None)
        guard_rate(db, "finance_connect_session", str(owner), 30, 3600)
        record_rate(db, "finance_connect_session", str(owner), 3600)
        if os.getenv("STRIPE_EMBEDDED_FINANCE_ENABLED", "false").lower() != "true":
            raise HTTPException(409, "stripe_finance_not_enabled")
        profile = db.get(OrganizerFinanceProfile, owner)
        connected_account = profile.stripe_account_id if profile else None
        if not connected_account or not _ACCOUNT.fullmatch(connected_account):
            raise HTTPException(409, "stripe_organizer_not_connected")
        try:
            current_mode = mode()
            if current_mode == "disabled":
                raise StripeSandboxError("stripe_checkout_disabled")
            if current_mode == "live":
                from demo_stripe_pilot import merchant_access_allowed
                if not merchant_access_allowed(owner, profile.ico, profile.legal_name, connected_account):
                    raise HTTPException(403, "pilot_finance_not_allowed")
            # Account Sessions work with v1 and v2 connected account IDs.
            result = _request("POST", "/v1/account_sessions", data={
                "account": connected_account,
                "components[account_onboarding][enabled]": "true",
                "components[notification_banner][enabled]": "true",
                "components[account_management][enabled]": "true",
                "components[payments][enabled]": "true",
                "components[payments][features][refund_management]": "true",
                "components[payments][features][dispute_management]": "true",
                "components[payouts][enabled]": "true",
                "components[disputes_list][enabled]": "true",
                "components[balance_report][enabled]": "true",
                "components[payout_reconciliation_report][enabled]": "true",
            })
            secret = result.get("client_secret")
            if (not isinstance(secret, str) or not 20 < len(secret) < 512 or
                    result.get("account") != connected_account):
                raise StripeSandboxError("invalid_connect_session")
            public_key = publishable_key()
        except StripeSandboxError:
            raise HTTPException(503, "stripe_finance_unavailable") from None
        access_audit(db, request, account.id, owner, "stripe_embedded_session_created")
        return {"client_secret": secret, "publishable_key": public_key}

    @app.post("/demo/manage/finance/stripe-refresh")
    def stripe_refresh_capabilities(request: Request,
                                    account=Depends(signed_in), db: Session = Depends(get_db)):
        """Revalidate seller merchant capability against Stripe, never the browser."""
        from demo_stripe_provider import account_ready, mode
        from demo_stripe_sandbox import StripeSandboxError

        owner = authorized_owner(db, account, None)
        guard_rate(db, "finance_stripe_refresh", str(owner), 12, 3600)
        record_rate(db, "finance_stripe_refresh", str(owner), 3600)
        row = db.query(OrganizerFinanceProfile).filter(
            OrganizerFinanceProfile.owner_account_id == owner).with_for_update().first()
        if not row or not row.stripe_account_id:
            raise HTTPException(409, "stripe_organizer_not_connected")
        try:
            current_mode = mode()
            if current_mode == "disabled":
                raise StripeSandboxError("stripe_checkout_disabled")
            if current_mode == "live":
                from demo_stripe_pilot import merchant_access_allowed
                if not merchant_access_allowed(owner, row.ico, row.legal_name, row.stripe_account_id):
                    raise HTTPException(403, "pilot_finance_not_allowed")
            ready = account_ready(row.stripe_account_id)
        except StripeSandboxError:
            raise HTTPException(503, "stripe_finance_unavailable") from None
        row.charges_enabled = ready
        row.payouts_enabled = ready
        access_audit(db, request, account.id, owner, "stripe_capabilities_refreshed")
        return {"stripe_ready": ready, "legal_details_verified": bool(row.verified_at)}

    @app.post("/demo/manage/finance/pilot-seller-review")
    def pilot_seller_review(payload: PilotSellerReview, request: Request,
                            account=Depends(signed_in), db: Session=Depends(get_db)):
        """Explicit human review of pinned billing identity, not contract approval."""
        from demo_stripe_pilot import merchant_access_allowed
        from demo_stripe_provider import account_ready, payout_destination_ready, mode
        from demo_stripe_sandbox import StripeSandboxError
        if role_for(db, account)!="global_admin" or account.id==payload.owner_account_id:
            raise HTTPException(403,"independent_pilot_admin_required")
        if payload.confirm_review is not True:
            raise HTTPException(422,"explicit_review_required")
        if qa_relaxed_auth() or not valid_owner(db,payload.owner_account_id):
            raise HTTPException(403,"pilot_seller_review_not_allowed")
        try:
            if mode() != "live":
                raise StripeSandboxError("live_review_required")
        except StripeSandboxError:
            raise HTTPException(409,"pilot_seller_review_not_allowed") from None
        guard_rate(db,"finance_pilot_review",str(account.id),5,3600)
        record_rate(db,"finance_pilot_review",str(account.id),3600)
        if os.getenv("STRIPE_PILOT_NEW_SALES") == "YES":
            raise HTTPException(409,"pilot_pause_required_for_review")
        # Rate recording commits, so consume the OTP before taking the seller lock.
        sensitive_otp(db,account.id,payload.mfa_code)
        profile = db.query(OrganizerFinanceProfile).filter(
            OrganizerFinanceProfile.owner_account_id==payload.owner_account_id).with_for_update().first()
        if (profile is None or profile.ico!=payload.expected_ico
                or profile.stripe_account_id!=payload.expected_connected_account
                or not valid_czech_ico(profile.ico or "") or profile.vat_status=="unverified"
                or not merchant_access_allowed(payload.owner_account_id, profile.ico,
                                               profile.legal_name, profile.stripe_account_id)
                or profile.stripe_account_id!=os.getenv("STRIPE_PILOT_CONNECTED_ACCOUNT")):
            raise HTTPException(409,"pilot_seller_identity_mismatch")
        if not account_ready(profile.stripe_account_id) or not payout_destination_ready(profile.stripe_account_id):
            raise HTTPException(409,"stripe_seller_not_verified")
        profile.verified_payout_sha256=os.getenv("STRIPE_PILOT_PAYOUT_SHA256")
        profile.verified_at=datetime.now(timezone.utc)
        profile.charges_enabled=True
        profile.payouts_enabled=True
        db.add(OrganizerFinanceAudit(owner_account_id=payload.owner_account_id,
            actor_account_id=account.id,action="pilot_billing_reviewed"))
        access_audit(db,request,account.id,payload.owner_account_id,"pilot_billing_reviewed")
        return {"reviewed":True}

    @app.put("/demo/manage/finance/profile")
    def update_finance_profile(payload: UpdateFinanceProfile, request: Request,
                               account=Depends(signed_in),
                               db: Session = Depends(get_db)):
        if not valid_owner(db, account.id):
            raise HTTPException(403, "organization_owner_required")
        guard_rate(db, "finance_profile_write", str(account.id), 6, 3600)
        record_rate(db, "finance_profile_write", str(account.id), 3600)
        sensitive_otp(db, account.id, payload.mfa_code)
        legal_name = payload.legal_name.strip()
        if len(legal_name) < 2 or not legal_name:
            raise HTTPException(422, "invalid_finance_legal_name")
        dic = (payload.dic or "").strip().upper() or None
        if dic and not re.fullmatch(r"[A-Z0-9]{3,32}", dic):
            raise HTTPException(422, "invalid_finance_dic")
        # Serialization by immutable owner ID; no self-approval of KYC/taxes.
        db.query(type(account)).filter(type(account).id == account.id).populate_existing().with_for_update().first()
        profile = db.query(OrganizerFinanceProfile).filter(OrganizerFinanceProfile.owner_account_id==account.id).with_for_update().first()
        if profile is not None:
            from demo_stripe_payments import StripeCheckoutAttempt
            if (profile.stripe_account_id or db.get(StripeAccountProvision, account.id) is not None
                    or db.query(StripeCheckoutAttempt.attempt_id).filter(StripeCheckoutAttempt.owner_account_id==account.id).first()):
                if (profile.legal_name, profile.ico, profile.dic, profile.vat_status) != (legal_name, payload.ico, dic, payload.vat_status):
                    raise HTTPException(409, "stripe_financial_history_locked")
                access_audit(db, request, account.id, account.id, "profile_unchanged")
                return profile_dict(profile)
        if profile is None:
            profile = OrganizerFinanceProfile(owner_account_id=account.id)
            db.add(profile)
        profile.legal_name, profile.ico, profile.dic = legal_name, payload.ico, dic
        profile.vat_status = payload.vat_status
        profile.verified_at = None
        profile.verified_payout_sha256 = None
        # Changing legal seller identity invalidates payout readiness.
        profile.charges_enabled = False
        profile.payouts_enabled = False
        db.add(OrganizerFinanceAudit(owner_account_id=account.id,
            actor_account_id=account.id, action="profile_updated"))
        access_audit(db, request, account.id, account.id, "profile_updated")
        return profile_dict(profile)

    @app.get("/demo/manage/finance/entries")
    def finance_entries(request: Request, organization_id: int | None = None, month: str | None = None,
                        currency: str = "CZK", account=Depends(signed_in),
                        db: Session = Depends(get_db)):
        owner = authorized_owner(db, account, organization_id)
        period, _, _ = month_bounds(month)
        ledger = rows(db, owner, period, currency)
        if len(ledger) > 10000:
            raise HTTPException(409, "finance_month_requires_reconciliation")
        result = {"entries": [entry_dict(row) for row in ledger]}
        access_audit(db, request, account.id, owner, "entries_viewed")
        return result

    @app.post("/demo/manage/finance/export")
    def finance_export(payload: FinanceExportRequest, request: Request,
                       account=Depends(signed_in),
                       db: Session = Depends(get_db)):
        owner = authorized_owner(db, account, payload.organization_id)
        guard_rate(db, "finance_export", str(account.id), 12, 3600)
        record_rate(db, "finance_export", str(account.id), 3600)
        sensitive_otp(db, account.id, payload.mfa_code)
        period, _, _ = month_bounds(payload.month)
        ledger = rows(db, owner, period, payload.currency)
        if len(ledger) > 10000:
            raise HTTPException(409, "finance_month_requires_reconciliation")
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(("id", "date_utc", "event_id", "category", "amount_minor", "currency", "order_reference"))
        for item in ledger:
            writer.writerow((item.id, item.occurred_at.isoformat(), item.event_id,
                             item.category, item.amount_minor, item.currency,
                             finance_csv_reference(item.order_reference)))
        access_audit(db, request, account.id, owner, "csv_exported")
        return {"filename": f"tickettreat-finance-{owner}-{period}-{payload.currency}.csv",
                "csv": output.getvalue()}

    @app.get("/demo/manage/finance/documents")
    def finance_documents(request: Request, organization_id: int | None = None,
                          account=Depends(signed_in), db: Session = Depends(get_db)):
        owner = authorized_owner(db, account, organization_id)
        guard_rate(db, "finance_documents", str(account.id), 90, 3600)
        record_rate(db, "finance_documents", str(account.id), 3600)
        documents = db.query(FinanceDocument).filter(
            FinanceDocument.owner_account_id == owner).order_by(
            FinanceDocument.issued_at.desc()).limit(200).all()
        # Private storage keys and document bytes must never enter a listing.
        result = {"documents": [{"id": item.id, "kind": item.kind,
                                "document_number": item.document_number,
                                "issued_at": item.issued_at.isoformat()} for item in documents],
                "notice": "Immutable payment confirmations and internal accounting PDFs. "
                          "None is a VAT invoice or tax deduction receipt."}
        access_audit(db, request, account.id, owner, "documents_viewed")
        return result

    @app.get("/demo/manage/finance/documents/{document_id}/download")
    def finance_document_pdf(document_id: int, request: Request,
                             account=Depends(signed_in), db: Session = Depends(get_db)):
        from demo_finance_documents import verified_document_bytes
        owner = authorized_owner(db, account, None)
        guard_rate(db, "finance_document_download", str(owner), 60, 3600)
        record_rate(db, "finance_document_download", str(owner), 3600)
        document = db.query(FinanceDocument).filter(
            FinanceDocument.id == document_id,
            FinanceDocument.owner_account_id == owner).first()
        if document is None:
            raise HTTPException(404, "finance_document_not_found")
        try:
            body = verified_document_bytes(db, document)
        except ValueError:
            LOG.error("finance_document_integrity_failure id=%s", document_id)
            raise HTTPException(409, "finance_document_integrity_failure") from None
        access_audit(db, request, account.id, owner, "document_downloaded")
        return Response(content=body, media_type="application/pdf", headers={
            "Content-Disposition": f'attachment; filename="{document.document_number}.pdf"',
            "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})

    @app.post("/demo/manage/finance/documents/accounting-packet", status_code=201)
    def generate_accounting_packet(payload: GenerateAccountingPacket, request: Request,
                                   account=Depends(signed_in), db: Session = Depends(get_db)):
        """MFA creates an immutable internal PDF snapshot, never a tax invoice."""
        from demo_finance_documents import seller_identity, store_document
        owner = authorized_owner(db, account, None)
        guard_rate(db, "finance_document_generate", str(owner), 6, 3600)
        record_rate(db, "finance_document_generate", str(owner), 3600)
        sensitive_otp(db, owner, payload.mfa_code)
        period, _, _ = month_bounds(payload.month)
        ledger = rows(db, owner, period, payload.currency)
        if len(ledger) > 10000:
            raise HTTPException(409, "finance_month_requires_reconciliation")
        expenses = expense_rows(db, owner, period, payload.currency)
        financial = totals(ledger)
        statement = db.query(StripeReconciliationRun).filter(
            StripeReconciliationRun.owner_account_id == owner,
            StripeReconciliationRun.period == period,
            StripeReconciliationRun.currency == payload.currency,
        ).order_by(StripeReconciliationRun.created_at.desc(),
                   StripeReconciliationRun.id.desc()).first()
        matched = bool(statement and statement.provider_complete and
                       statement.provider_charge_minor == financial["gross_sales_minor"] and
                       statement.provider_refund_minor == financial["refunds_minor"])
        fees = statement.provider_fee_minor if matched else None
        costs = sum(int(item.amount_minor) for item in expenses)
        snapshot = {"seller": seller_identity(db, owner, require_verified=False) or {},
                    "month": period, "currency": payload.currency,
                    "totals": {"sales": financial["gross_sales_minor"],
                               "refunds": financial["refunds_minor"],
                               "expenses": costs, "provider_fees": fees,
                               "matched": matched,
                               "verified_vat": financial["verified_tax_minor"],
                               "stripe_paid_payout": statement.payout_stripe_paid_minor if statement and statement.payout_status_complete else None,
                               "stripe_in_flight_payout": statement.payout_in_flight_minor if statement and statement.payout_status_complete else None,
                               "stripe_failed_payout": statement.payout_failed_minor if statement and statement.payout_status_complete else None,
                               "provisional_result": (
                                   financial["gross_sales_minor"]-financial["refunds_minor"]-fees-costs
                                   if fees is not None else None)},
                    "expenses": [{"date": row.expense_date.isoformat(),
                                  "category": row.category, "reference": row.reference,
                                  "amount_minor": row.amount_minor} for row in expenses],
                    "ledger_source_keys": [row.source_key for row in ledger],
                    "stripe_statement_run_id": statement.id if statement else None,
                    "test_mode": False}
        digest = hashlib.sha256(json.dumps(
            snapshot, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()
        document = store_document(db, owner=owner, kind="accounting_report",
                                  source_key=f"monthly:{period}:{payload.currency}:{digest}",
                                  snapshot=snapshot)
        access_audit(db, request, account.id, owner, "accounting_pdf_created")
        return {"document": {"id": document.id, "kind": document.kind,
                              "document_number": document.document_number,
                              "issued_at": document.issued_at.isoformat()},
                "tax_document": False, "matched": matched,
                "notice": "Internal accountant packet only; tax invoice issuance is disabled."}

    @app.get("/demo/manage/finance/events")
    def finance_events(request: Request, account=Depends(signed_in), db: Session = Depends(get_db)):
        """Only own events can be associated with manually recorded expenses."""
        from demo_roles import EventOwnership
        from db.models import Event
        owner = authorized_owner(db, account, None)
        entries = db.query(Event).join(EventOwnership, EventOwnership.event_id == Event.id).filter(
            EventOwnership.owner_account_id == owner).order_by(Event.id.desc()).limit(500).all()
        result = {"events": [{"id": event.id, "title": event.title,
                              "starts_at": event.starts_at.isoformat() if event.starts_at else None}
                             for event in entries]}
        access_audit(db, request, account.id, owner, "expense_events_viewed")
        return result

    @app.get("/demo/manage/finance/expenses")
    def finance_expenses(request: Request, organization_id: int | None = None,
                         month: str | None = None, currency: str = "CZK",
                         account=Depends(signed_in), db: Session = Depends(get_db)):
        owner = authorized_owner(db, account, organization_id)
        period, _, _ = month_bounds(month)
        entries = expense_rows(db, owner, period, currency)
        original_ids = [row.id for row in entries if row.entry_type == "expense"]
        reversed_ids = {value for (value,) in db.query(OrganizerExpenseEntry.reverses_entry_id).filter(
            OrganizerExpenseEntry.owner_account_id == owner,
            OrganizerExpenseEntry.reverses_entry_id.in_(original_ids)).all()} if original_ids else set()
        categories = {name: sum(row.amount_minor for row in entries if row.category == name)
                      for name in sorted(EXPENSE_CATEGORIES)}
        result = {"month": period, "currency": currency,
                  "entries": [expense_dict(row, reversed_ids) for row in entries],
                  "summary": {"manual_expenses_minor": sum(row.amount_minor for row in entries),
                              "entry_count": len(entries), "by_category": categories},
                  "notice": "Organizer-entered records only; not independently verified, "
                            "not tax deductions or official invoices."}
        access_audit(db, request, account.id, owner, "expenses_viewed")
        return result

    @app.post("/demo/manage/finance/expenses")
    def add_finance_expense(payload: CreateExpense, request: Request,
                            account=Depends(signed_in), db: Session = Depends(get_db)):
        from demo_roles import EventOwnership
        owner = authorized_owner(db, account, None)
        if payload.event_id is not None and not db.query(EventOwnership).filter(
                EventOwnership.event_id == payload.event_id,
                EventOwnership.owner_account_id == owner).first():
            raise HTTPException(403, "finance_event_not_owned")
        guard_rate(db, "finance_expense_write", str(owner), 30, 3600)
        record_rate(db, "finance_expense_write", str(owner), 3600)
        sensitive_otp(db, owner, payload.mfa_code)
        row = OrganizerExpenseEntry(
            owner_account_id=owner, actor_account_id=account.id, event_id=payload.event_id,
            entry_type="expense", reverses_entry_id=None,
            category=payload.category, amount_minor=payload.amount_minor,
            currency=payload.currency, expense_date=payload.expense_date,
            supplier=optional_text(payload.supplier),
            reference=optional_text(payload.reference), note=optional_text(payload.note))
        db.add(row)
        access_audit(db, request, account.id, owner, "expense_recorded")
        return {"entry": expense_dict(row), "status": "self_reported"}

    @app.post("/demo/manage/finance/expenses/{expense_id}/reverse")
    def reverse_finance_expense(expense_id: int, payload: ReverseExpense, request: Request,
                                account=Depends(signed_in), db: Session = Depends(get_db)):
        owner = authorized_owner(db, account, None)
        guard_rate(db, "finance_expense_write", str(owner), 30, 3600)
        # Both rate recording and sensitive_otp commit internally, so complete
        # them BEFORE taking the record lock to prevent concurrent reversals.
        record_rate(db, "finance_expense_write", str(owner), 3600)
        sensitive_otp(db, owner, payload.mfa_code)
        original = db.query(OrganizerExpenseEntry).filter(
            OrganizerExpenseEntry.id == expense_id,
            OrganizerExpenseEntry.owner_account_id == owner).with_for_update().first()
        if original is None:
            raise HTTPException(404, "finance_expense_not_found")
        if original.entry_type != "expense" or db.query(OrganizerExpenseEntry.id).filter(
                OrganizerExpenseEntry.reverses_entry_id == original.id).first():
            raise HTTPException(409, "finance_expense_already_reversed")
        correction = OrganizerExpenseEntry(
            owner_account_id=owner, actor_account_id=account.id,
            event_id=original.event_id, entry_type="reversal",
            reverses_entry_id=original.id, category=original.category,
            amount_minor=-original.amount_minor, currency=original.currency,
            expense_date=datetime.now(PRAGUE).date(), supplier=original.supplier,
            reference=original.reference, note=payload.reason.strip())
        db.add(correction)
        access_audit(db, request, account.id, owner, "expense_reversed")
        return {"entry": expense_dict(correction), "status": "reversed"}

    @app.post("/demo/manage/finance/expenses/export")
    def finance_expenses_export(payload: ExportExpenses, request: Request,
                                account=Depends(signed_in), db: Session = Depends(get_db)):
        owner = authorized_owner(db, account, payload.organization_id)
        guard_rate(db, "finance_expense_export", str(owner), 12, 3600)
        record_rate(db, "finance_expense_export", str(owner), 3600)
        sensitive_otp(db, owner, payload.mfa_code)
        period, _, _ = month_bounds(payload.month)
        entries = expense_rows(db, owner, period, payload.currency)
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(("id", "date", "event_id", "entry_type", "reverses_entry_id",
                         "category", "amount_minor", "currency", "supplier", "reference", "note"))
        for row in entries:
            writer.writerow((row.id, row.expense_date.isoformat(), row.event_id,
                             row.entry_type, row.reverses_entry_id, row.category,
                             row.amount_minor, row.currency, finance_csv_reference(row.supplier),
                             finance_csv_reference(row.reference), finance_csv_reference(row.note)))
        access_audit(db, request, account.id, owner, "expense_csv_exported")
        return {"filename": f"tickettreat-self-reported-expenses-{owner}-{period}-{payload.currency}.csv",
                "csv": output.getvalue(), "verified": False}

    def signing_context(db, account, lock=False):
        from demo_accounts import _verified_email
        cs, en = contract_for(db, "cs", lock), contract_for(db, "en", lock)
        if qa_relaxed_auth() or not valid_owner(db, account.id) or not active_release(cs, en) or not delivery_enabled() or not current_seal_key_id() or not _verified_email(db, account.id):
            return None
        q = db.query(ContractSigningApproval).filter_by(owner_account_id=account.id, version=cs.version)
        approval = (q.populate_existing().with_for_update() if lock else q).first()
        profile_q = db.query(OrganizerFinanceProfile).filter_by(owner_account_id=account.id)
        profile = (profile_q.populate_existing().with_for_update() if lock else profile_q).first()
        identity = approved_identity(approval, account, profile, cs, en)
        return (cs, en, approval, identity) if operator_matches(identity) else None

    @app.get("/demo/manage/finance/contract")
    def current_contract(request: Request, language: str = "cs", organization_id: int | None = None,
                         account=Depends(signed_in), db: Session = Depends(get_db)):
        owner = authorized_owner(db, account, organization_id)
        if language not in DECLARATION:
            raise HTTPException(422, "invalid_contract_language")
        archive = db.query(ContractEvidence).filter_by(owner_account_id=owner).order_by(ContractEvidence.id.desc()).limit(100).all()
        history = [{"id": item.id, "version": item.version, "pdf_sha256": item.pdf_sha256}
                   for item in archive]
        context = signing_context(db, account)
        if not context:
            return {"status": "pending_legal_review", "contract": None, "accepted": False, "history": history}
        cs, en, approval, identity = context
        contract = cs if language == "cs" else en
        existing = db.query(ContractEvidence).filter_by(owner_account_id=owner, version=cs.version).first()
        if existing and not bound_evidence(existing, db.get(OrganizerContractAcceptance, existing.acceptance_id), approval, cs, en):
            raise HTTPException(409, "contract_integrity_check_failed")
        result = {"status": "published", "accepted": existing is not None, "history": history,
                  "contract": {"id": contract.id, "version": contract.version, "language": language,
                               "body": contract.body, "sha256": contract.sha256,
                               "approval_id": approval.id, "identity": {k:v for k,v in identity.items() if k not in {"authority_reference","operator_offer_reference","material_terms_cs","material_terms_en"}},
                               "material_terms": identity["material_terms_"+language],
                               "declaration": DECLARATION[language]}}
        access_audit(db, request, account.id, owner, "contract_viewed")
        return result

    @app.post("/demo/manage/finance/contract/accept")
    def accept_contract(payload: AcceptContract, request: Request,
                        account=Depends(signed_in), db: Session = Depends(get_db)):
        if qa_relaxed_auth() or not payload.confirm_authority or not valid_owner(db, account.id):
            raise HTTPException(403, "organization_signatory_required")
        guard_rate(db, "finance_contract_write", str(account.id), 6, 3600)
        record_rate(db, "finance_contract_write", str(account.id), 3600)
        sensitive_otp(db, account.id, payload.mfa_code)
        db.query(type(account)).filter(type(account).id == account.id).with_for_update().first()
        context = signing_context(db, account, lock=True)
        if not context:
            raise HTTPException(409, "contract_approval_required")
        cs, en, approval, identity = context
        chosen = next((v for v in (cs, en) if v.id == payload.contract_id and v.sha256 == payload.digest), None)
        if not chosen or payload.approval_id != approval.id:
            raise HTTPException(409, "contract_version_not_current")
        existing = db.query(ContractEvidence).filter_by(owner_account_id=account.id, version=cs.version).first()
        if existing:
            if not bound_evidence(existing, db.get(OrganizerContractAcceptance, existing.acceptance_id), approval, cs, en):
                raise HTTPException(409, "contract_integrity_check_failed")
            access_audit(db, request, account.id, account.id, "contract_already_accepted")
            return {"status": "already_accepted", "contract_id": cs.id, "evidence_id": existing.id}
        if db.query(OrganizerContractAcceptance).filter(
                OrganizerContractAcceptance.owner_account_id == account.id,
                OrganizerContractAcceptance.contract_id.in_([cs.id, en.id])).first():
            raise HTTPException(409, "legacy_contract_requires_new_version")
        now = datetime.now(timezone.utc)
        record = OrganizerContractAcceptance(owner_account_id=account.id, signer_account_id=account.id,
                    contract_id=cs.id, contract_sha256=cs.sha256, accepted_at=now, signature_method="web_mfa_ack")
        db.add(record)
        db.flush()
        snapshot = {"acceptance_id": record.id, "owner_account_id": account.id, "signer_account_id": account.id,
                    "identity": identity, "approval_id": approval.id, "reviewer_account_id": approval.reviewer_account_id,
                    "reviewed_at": approval.reviewed_at.isoformat(), "accepted_at_utc": now.isoformat(),
                    "version": cs.version, "cs_sha256": cs.sha256, "en_sha256": en.sha256,
                    "language": chosen.language, "declaration": DECLARATION[chosen.language],
                    "method": "web_mfa_ack", "confirmed_authority": True, "confirmed_terms": True, "request_id": getattr(request.state, "incident_request_id", None)}
        body = canonical({**snapshot, "body_cs": cs.body, "body_en": en.body})
        pdf = make_pdf(snapshot, cs.body, en.body)
        row = ContractEvidence(acceptance_id=record.id, owner_account_id=account.id, approval_id=approval.id,
                               version=cs.version, evidence_json=body, evidence_sha256=evidence_digest(body),
                               pdf_bytes=pdf, pdf_sha256=evidence_digest(pdf),
                               seal_key_id=current_seal_key_id())
        row.seal_hmac = seal_for(row)
        db.add(row)
        db.flush()
        queue_contract_copy(db, row, identity, chosen.language)
        access_audit(db, request, account.id, account.id, "contract_accepted")
        return {"status": "accepted", "contract_id": cs.id, "evidence_id": row.id, "signature_method": "web_mfa_ack"}

    @app.get("/demo/manage/finance/contract/archive/{evidence_id}")
    def contract_archive(evidence_id: int, request: Request, account=Depends(signed_in),
                         db: Session = Depends(get_db)):
        if qa_relaxed_auth():
            raise HTTPException(403, "contract_archive_not_available_in_qa")
        owner = authorized_owner(db, account, None)
        row = db.query(ContractEvidence).filter_by(id=evidence_id, owner_account_id=owner).first()
        if row is None:
            raise HTTPException(404, "contract_not_found")
        if not evidence_valid(row):
            raise HTTPException(409, "contract_integrity_check_failed")
        access_audit(db, request, account.id, owner, "contract_archive_downloaded")
        return Response(content=bytes(row.pdf_bytes), media_type="application/pdf", headers={
            "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff",
            "Content-Disposition": f'attachment; filename="tickettreat-agreement-{row.id}.pdf"'})

    @app.get("/demo/manage/finance/contract/archive/{evidence_id}/source")
    def contract_archive_source(evidence_id: int, request: Request, account=Depends(signed_in),
                                db: Session = Depends(get_db)):
        if qa_relaxed_auth():
            raise HTTPException(403, "contract_archive_not_available_in_qa")
        owner = authorized_owner(db, account, None)
        row = db.query(ContractEvidence).filter_by(id=evidence_id, owner_account_id=owner).first()
        if row is None:
            raise HTTPException(404, "contract_not_found")
        if not evidence_valid(row):
            raise HTTPException(409, "contract_integrity_check_failed")
        data = json.loads(row.evidence_json)
        # Exact texts and public-facing metadata; keep internal authority evidence private.
        data["identity"] = {k:v for k,v in data["identity"].items()
                            if k not in {"authority_reference","operator_offer_reference"}}
        data.pop("reviewer_account_id", None)
        data.pop("request_id", None)
        data.pop("owner_account_id", None)
        data.pop("signer_account_id", None)
        access_audit(db, request, account.id, owner, "contract_source_downloaded")
        return {"source": data, "pdf_sha256": row.pdf_sha256}

    def require_contract_reviewer(db, account):
        pinned = {part.strip() for part in os.getenv("TT_ECONTRACT_REVIEWER_IDS", "").split(",")}
        if (qa_relaxed_auth() or os.getenv("TT_ECONTRACT_REVIEW_ENABLED") != "YES"
                or str(account.id) not in pinned or role_for(db, account) != "global_admin"
                or not valid_owner(db, account.id)):
            raise HTTPException(403, "independent_contract_reviewer_required")

    @app.post("/demo/manage/finance/contract/review")
    def review_contract_signer(payload: ReviewContractSigner, request: Request,
                               account=Depends(signed_in), db: Session = Depends(get_db)):
        from demo_accounts import WebAccount, _verified_email
        require_contract_reviewer(db, account)
        if not _verified_email(db, account.id):
            raise HTTPException(403, "contract_reviewer_email_unverified")
        if account.id == payload.owner_account_id:
            raise HTTPException(403, "independent_contract_reviewer_required")
        guard_rate(db, "contract_reviewer_write", str(account.id), 10, 3600)
        record_rate(db, "contract_reviewer_write", str(account.id), 3600)
        sensitive_otp(db, account.id, payload.mfa_code)
        target = db.query(WebAccount).filter_by(id=payload.owner_account_id).populate_existing().with_for_update().first()
        if not target or not valid_owner(db, target.id) or not _verified_email(db, target.id):
            raise HTTPException(409, "contract_signer_not_verified")
        cs, en = contract_for(db, "cs", True), contract_for(db, "en", True)
        if not approved_release(cs, en) or (payload.version, payload.cs_sha256, payload.en_sha256) != (cs.version, cs.sha256, en.sha256):
            raise HTTPException(409, "contract_version_not_current")
        profile = db.query(OrganizerFinanceProfile).filter_by(owner_account_id=target.id).populate_existing().with_for_update().first()
        operator_name = os.getenv("TT_ECONTRACT_OPERATOR_NAME", "").strip()
        operator_ico = os.getenv("TT_ECONTRACT_OPERATOR_ICO", "").strip()
        operator_address = os.getenv("TT_ECONTRACT_OPERATOR_ADDRESS", "").strip()
        if (not profile or not profile.legal_name or not valid_czech_ico(profile.ico or "")
                or profile.ico != payload.expected_ico or not valid_czech_ico(operator_ico)
                or operator_ico == profile.ico or not operator_name or not operator_address
                or target.first_name + " " + target.last_name != payload.expected_signer_name or not target.email):
            raise HTTPException(409, "contract_identity_mismatch")
        if db.query(ContractSigningApproval).filter_by(owner_account_id=target.id, version=cs.version).first():
            raise HTTPException(409, "contract_approval_already_exists")
        identity = {"seller_name":profile.legal_name, "seller_ico":profile.ico,
                    "seller_address":payload.seller_address.strip(), "signer_name":payload.expected_signer_name,
                    "signer_email":target.email, "authority_reference":payload.authority_reference.strip(),
                    "operator_name":operator_name, "operator_ico":operator_ico, "operator_address":operator_address,
                    "operator_offer_reference":payload.operator_offer_reference.strip(),
                    "material_terms_cs":payload.material_terms_cs.strip(),
                    "material_terms_en":payload.material_terms_en.strip()}
        approval = ContractSigningApproval(owner_account_id=target.id, signer_account_id=target.id,
                    reviewer_account_id=account.id, version=cs.version, cs_sha256=cs.sha256, en_sha256=en.sha256,
                    identity_json=canonical(identity), reviewed_at=datetime.now(timezone.utc))
        if not approved_identity(approval, target, profile, cs, en):
            raise HTTPException(409, "contract_identity_mismatch")
        db.add(approval)
        db.flush()
        access_audit(db, request, account.id, target.id, "contract_signer_reviewed")
        return {"approval_id":approval.id, "version":cs.version, "status":"reviewed"}

    @app.post("/demo/manage/finance/contract/review/{approval_id}/revoke")
    def revoke_contract_signer(approval_id: int, payload: RevokeContractSigner, request: Request,
                               account=Depends(signed_in), db: Session=Depends(get_db)):
        require_contract_reviewer(db, account)
        if account.id == payload.owner_account_id:
            raise HTTPException(403, "independent_contract_reviewer_required")
        guard_rate(db, "contract_reviewer_write", str(account.id), 10, 3600)
        record_rate(db, "contract_reviewer_write", str(account.id), 3600)
        sensitive_otp(db, account.id, payload.mfa_code)
        approval = db.query(ContractSigningApproval).filter_by(id=approval_id, owner_account_id=payload.owner_account_id,
                                                              version=payload.version).with_for_update().first()
        if not approval:
            raise HTTPException(404, "contract_approval_not_found")
        if approval.revoked_at is None:
            approval.revoked_at=datetime.now(timezone.utc)
        access_audit(db, request, account.id, payload.owner_account_id, "contract_signer_revoked")
        return {"status":"revoked"}
