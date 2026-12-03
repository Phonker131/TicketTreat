"""Immutable, merchant-owned financial evidence PDFs (never VAT invoices).

Only signed, independently reconciled Stripe events create transaction PDFs.
An accountant packet is an explicit MFA-approved snapshot of existing records.
No unverified tax rate, buyer address, payout or bank credit is fabricated.
"""
from __future__ import annotations

import hashlib
import io
import json
from datetime import datetime, timezone
from decimal import Decimal
from html import escape
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import HRFlowable, KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from sqlalchemy.orm import Session

from demo_finance import (FinanceDocument, FinanceDocumentPayload,
                          OrganizerFinanceProfile, valid_czech_ico)

MAX_PDF_BYTES = 1_500_000
DOCS_VERSION = "evidence-v1"


def _fonts() -> None:
    """Bundle a complete Czech font; default PDF fonts lose ř/ů/ť/č/ň."""
    if "TT-DejaVu" not in pdfmetrics.getRegisteredFontNames():
        directory = Path(__file__).resolve().parent / "assets" / "fonts"
        pdfmetrics.registerFont(TTFont("TT-DejaVu", str(directory / "DejaVuSans.ttf")))
        pdfmetrics.registerFont(TTFont("TT-DejaVu-Bold", str(directory / "DejaVuSans-Bold.ttf")))


def _money(value: int | None, currency: str) -> str:
    if value is None:
        return "Not verified"
    formatted = f"{Decimal(value) / Decimal(100):,.2f}".replace(",", " ")
    return f"{formatted} {currency}"


def _paragraph(value: object, style: ParagraphStyle) -> Paragraph:
    # Vendor / event text is data, never ReportLab markup.
    return Paragraph(escape(str(value if value is not None else "—")), style)


def render_evidence_pdf(snapshot: dict) -> bytes:
    """Render fixed A4 PDFs, with a visible statement of evidentiary limits."""
    _fonts()
    regular = ParagraphStyle("tt-regular", fontName="TT-DejaVu", fontSize=9.2,
                             leading=15, textColor=colors.HexColor("#17283F"), spaceAfter=6)
    small = ParagraphStyle("tt-small", parent=regular, fontSize=7.7, leading=12)
    title = ParagraphStyle("tt-title", parent=regular, fontName="TT-DejaVu-Bold",
                           fontSize=19, leading=24, spaceAfter=13)
    heading = ParagraphStyle("tt-heading", parent=regular, fontName="TT-DejaVu-Bold",
                             fontSize=10.5, leading=15, spaceBefore=10, spaceAfter=7)
    right = ParagraphStyle("tt-right", parent=small, alignment=TA_RIGHT)
    label = ParagraphStyle("tt-label", parent=small, textColor=colors.HexColor("#62748A"))
    buffer = io.BytesIO()
    document = SimpleDocTemplate(buffer, pagesize=A4, rightMargin=19*mm,
                                 leftMargin=19*mm, topMargin=22*mm, bottomMargin=20*mm,
                                 title="TicketTreat accounting evidence", author="TicketTreat")
    story = [Paragraph("TICKETTREAT  /  FINANCE RECORD", small),
             HRFlowable(width="100%", thickness=1, color=colors.HexColor("#CDD8E7")),
             Spacer(1, 9)]
    kind = snapshot["kind"]
    names = {"payment_confirmation": "Potvrzení o platbě / Payment confirmation",
             "refund_confirmation": "Potvrzení o vrácení / Refund confirmation",
             "accounting_report": "Měsíční účetní přehled / Monthly accounting report"}
    story += [Paragraph(names[kind], title),
              _paragraph(snapshot["number"], heading)]
    if snapshot.get("test_mode"):
        story.append(Paragraph("STRIPE SANDBOX / TEST ONLY — NOT A REAL PAYMENT OR TAX DOCUMENT", heading))
    seller = snapshot.get("seller") or {}
    def pair_rows(items):
        cells = [[_paragraph(a, label), _paragraph(b, regular)] for a, b in items]
        table = Table(cells, colWidths=[42*mm, 129*mm], hAlign="LEFT")
        table.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"),
                                   ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                                   ("TOPPADDING", (0, 0), (-1, -1), 2)]))
        return table
    story.append(pair_rows([
        ("Vystavitel / Issuer", seller.get("legal_name") or "Unverified seller"),
        ("IČO", seller.get("ico") or "Unverified"),
        ("DIČ", seller.get("dic") or "—"),
        ("Vydáno UTC / Issued UTC", snapshot["issued_at"]),
        ("Režim / Mode", "STRIPE SANDBOX - TEST ONLY" if snapshot.get("test_mode") else "Provider evidence"),
    ]))
    if kind in {"payment_confirmation", "refund_confirmation"}:
        story.append(Paragraph("Ověřená platební událost / Verified provider event", heading))
        rows = [("Akce / Event", snapshot["event_title"]),
                ("Datum operace / Event date", snapshot["occurred_at"]),
                ("Objednávka / Order", snapshot["attempt_id"]),
                ("Stripe source", snapshot["source_key"]),
                ("Částka / Amount", _money(snapshot["amount_minor"], snapshot["currency"]))]
        if kind == "refund_confirmation":
            rows += [("Typ", "Confirmed refund delta, not a full-order cancellation"),
                     ("Původní platba", snapshot.get("original_document") or "Reference unavailable")]
        story.append(pair_rows(rows))
        story.append(Spacer(1, 16))
        note = ("Potvrzení ověřené platby / vrácení z Stripe Connect. "
                "Nejedná se o fakturu ani daňový doklad. "
                "Pro daňový doklad je nutné samostatné ověření DPH, DUZP a odběratele. "
                "This is payment evidence, not a VAT invoice or tax receipt.")
    else:
        story.append(Paragraph("Za období / Reporting period", heading))
        currency = snapshot["currency"]
        report = snapshot["totals"]
        story.append(pair_rows([
            ("Měsíc / Month", snapshot["month"]),
            ("Hrubé tržby / Gross", _money(report["sales"], currency)),
            ("Refundace / Refunds", _money(report["refunds"], currency)),
            ("Stripe poplatky / Fees", _money(report["provider_fees"], currency)),
            ("Vlastní výdaje / Self-reported costs", _money(report["expenses"], currency)),
            ("Průběžný výsledek / Provisional result", _money(report["provisional_result"], currency)),
            ("Stripe payout: paid", _money(report.get("stripe_paid_payout"), currency)),
            ("Stripe payout: in transit", _money(report.get("stripe_in_flight_payout"), currency)),
            ("Stripe payout: failed", _money(report.get("stripe_failed_payout"), currency)),
            ("Potvrzená bankovní platba", "Not independently verified"),
            ("Shoda Stripe / Ledger", "Yes" if report["matched"] else "Not verified"),
            ("DPH / VAT", _money(report.get("verified_vat"), currency)),
        ]))
        story.append(Paragraph("Výdaje / Self-reported expense entries", heading))
        lines = snapshot.get("expenses", [])
        if not lines:
            story.append(_paragraph("No entries for the selected period.", regular))
        else:
            data = [[_paragraph(x, small) for x in ("Date", "Category", "Reference", "Amount")]]
            for row in lines[:150]:
                data.append([_paragraph(row["date"], small),
                             _paragraph(row["category"], small),
                             _paragraph(row["reference"] or "—", small),
                             _paragraph(_money(row["amount_minor"], currency), right)])
            table = Table(data, colWidths=[25*mm, 38*mm, 64*mm, 44*mm], repeatRows=1)
            table.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#EFF4FA")),
                ("LINEBELOW", (0, 0), (-1, 0), .5, colors.HexColor("#C5D3E3")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#FAFCFF")]),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ]))
            story.append(table)
            if len(lines) > 150:
                story.append(_paragraph(f"PDF shows 150 of {len(lines)} expense entries. Export CSV for the complete register.", small))
        note = ("Interní účetní přehled, nikoli oficiální účetní závěrka, daňové přiznání "
                "nebo daňový doklad. Výdaje pořadatel vložil sám. Stripe poplatky "
                "a výsledek jsou dostupné jen po úplném odsouhlasení zdrojů. "
                "Stripe payout 'paid' neprokazuje připsání na účet. "
                "Do not double count the overlapping source records in the accompanying CSV.")
    story += [Spacer(1, 14), HRFlowable(width="100%", thickness=0.7,
                                       color=colors.HexColor("#CDD8E7")),
              Spacer(1, 10), _paragraph(note, small)]
    document.build(story)
    data = buffer.getvalue()
    if not data.startswith(b"%PDF-") or len(data) > MAX_PDF_BYTES:
        raise ValueError("finance_pdf_invalid_size")
    return data


def store_document(db: Session, *, owner: int, kind: str, source_key: str,
                   snapshot: dict) -> FinanceDocument:
    """A deterministic idempotent write, within the caller's SQL transaction."""
    existing = db.query(FinanceDocument).join(
        FinanceDocumentPayload, FinanceDocumentPayload.document_id == FinanceDocument.id).filter(
        FinanceDocumentPayload.owner_account_id == owner,
        FinanceDocumentPayload.source_key == source_key).first()
    if existing:
        return existing
    digest = hashlib.sha256(source_key.encode("utf-8")).hexdigest()[:24].upper()
    number = "TT-" + ({"payment_confirmation": "PAY", "refund_confirmation": "REF",
                      "accounting_report": "ACC"}[kind]) + "-" + digest
    issued = datetime.now(timezone.utc)
    record = {**snapshot, "version": DOCS_VERSION, "kind": kind,
              "number": number, "issued_at": issued.isoformat()}
    pdf = render_evidence_pdf(record)
    meta = FinanceDocument(owner_account_id=owner, kind=kind,
                           document_number=number, sha256=hashlib.sha256(pdf).hexdigest(),
                           storage_key="db-pdf:"+source_key, issued_at=issued)
    db.add(meta)
    db.flush()
    db.add(FinanceDocumentPayload(document_id=meta.id, owner_account_id=owner,
                                  source_key=source_key,
                                  snapshot_json=json.dumps(record, ensure_ascii=False, sort_keys=True),
                                  pdf_bytes=pdf, created_at=issued))
    return meta


def seller_identity(db: Session, owner: int, *, require_verified: bool) -> dict | None:
    profile = db.get(OrganizerFinanceProfile, owner)
    if not profile:
        return None if require_verified else {}
    if require_verified and (not profile.verified_at or not profile.legal_name or
                             not profile.ico or not valid_czech_ico(profile.ico)):
        return None
    return {"legal_name": profile.legal_name, "ico": profile.ico,
            "dic": profile.dic, "vat_status": profile.vat_status}


def record_transaction_document(db: Session, *, owner: int, kind: str,
                                source_key: str, attempt_id: str,
                                event_title: str, amount_minor: int,
                                currency: str, occurred_at: datetime,
                                test_mode: bool) -> FinanceDocument | None:
    """Called only by independently verified Stripe webhook code."""
    if kind not in {"payment_confirmation", "refund_confirmation"} or amount_minor <= 0:
        raise ValueError("invalid_transaction_document")
    from demo_qa_access import qa_relaxed_auth
    qa_test = test_mode and qa_relaxed_auth()
    from demo_stripe_payments import StripeCheckoutAttempt
    attempt = db.get(StripeCheckoutAttempt,attempt_id)
    seller = None
    if attempt is not None and attempt.owner_account_id != owner:
        raise ValueError("payment_document_owner_mismatch")
    if attempt is not None and attempt.seller_snapshot_json:
        try:
            snapshot = json.loads(attempt.seller_snapshot_json)
            if (isinstance(snapshot,dict) and set(snapshot)=={"legal_name","ico","dic","vat_status"}
                    and isinstance(snapshot["legal_name"],str) and 2<=len(snapshot["legal_name"])<=255
                    and isinstance(snapshot["ico"],str) and valid_czech_ico(snapshot["ico"])
                    and (snapshot["dic"] is None or isinstance(snapshot["dic"],str))
                    and snapshot["vat_status"] in {"unverified","non_payer","payer","exempt"}):
                seller = snapshot
        except (ValueError,TypeError):
            pass
    elif test_mode:
        # Legacy test attempts created before this migration only. A live
        # payment must not silently fall back to today's seller profile.
        seller = seller_identity(db, owner, require_verified=not qa_test)
    if qa_test and not (seller and seller.get("legal_name") and
                        valid_czech_ico(seller.get("ico") or "")):
        # A sandbox receipt must not invent an issuer, even though local legal
        # review can be deferred until production launch.
        return None
    if seller is None:
        # Paid tickets are still processed; a missing receipt is an explicit
        # onboarding/operations defect, never an invented legal identity.
        return None
    original = None
    if kind == "refund_confirmation":
        source = db.query(FinanceDocument).join(
            FinanceDocumentPayload, FinanceDocumentPayload.document_id == FinanceDocument.id).filter(
            FinanceDocumentPayload.owner_account_id == owner,
            FinanceDocumentPayload.source_key == "stripe-sale:" + attempt_id).first()
        original = source.document_number if source else None
    return store_document(db, owner=owner, kind=kind,
                          source_key=("stripe-sale:" if kind == "payment_confirmation" else "stripe-refund:") + source_key,
                          snapshot={"seller": seller, "event_title": event_title,
                                    "source_key": source_key, "amount_minor": amount_minor,
                                    "currency": currency, "attempt_id": attempt_id,
                                    "occurred_at": occurred_at.isoformat(), "test_mode": test_mode,
                                    "original_document": original})


def verified_document_bytes(db: Session, document: FinanceDocument) -> bytes:
    payload = db.get(FinanceDocumentPayload, document.id)
    if not payload or payload.owner_account_id != document.owner_account_id or not payload.pdf_bytes:
        raise ValueError("finance_document_missing_payload")
    data = bytes(payload.pdf_bytes)
    if len(data) > MAX_PDF_BYTES or hashlib.sha256(data).hexdigest() != document.sha256:
        raise ValueError("finance_document_integrity_failure")
    return data
