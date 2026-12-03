"""Evidence-backed private B2B electronic acceptance (not QES)."""
import hashlib
import io
import json
import os
from datetime import datetime, timezone

from sqlalchemy import BigInteger, Column, DateTime, ForeignKey, Integer, LargeBinary, String, Text, UniqueConstraint
from db.base import Base

METHOD = "web_mfa_ack"
DECLARATION = {
    "cs": "Potvrzuji, že jsem oprávněn jednat za uvedeného pořadatele, seznámil jsem se s úplným zněním a přílohami včetně omezení odpovědnosti a pověření Stripe a výslovně přijímám tuto smlouvu.",
    "en": "I confirm I am authorized to act for the identified organizer, have reviewed the complete agreement and annexes including the liability limitation and Stripe authorization, and expressly accept this agreement.",
}

class ContractSigningApproval(Base):
    __tablename__ = "tt_contract_signing_approvals"
    id = Column(Integer, primary_key=True)
    owner_account_id = Column(Integer, ForeignKey("demo_web_accounts.id"), nullable=False)
    signer_account_id = Column(Integer, ForeignKey("demo_web_accounts.id"), nullable=False)
    version = Column(String(40), nullable=False)
    cs_sha256 = Column(String(64), nullable=False)
    en_sha256 = Column(String(64), nullable=False)
    # Restricted offline reviewer supplies verified identity/authority, not self-reported fields.
    identity_json = Column(Text, nullable=False)
    reviewer_account_id = Column(Integer, ForeignKey("demo_web_accounts.id"), nullable=False)
    reviewed_at = Column(DateTime(timezone=True), nullable=False)
    revoked_at = Column(DateTime(timezone=True), nullable=True)
    __table_args__ = (UniqueConstraint("owner_account_id", "version", name="uq_contract_signing_approval"),)

class ContractEvidence(Base):
    __tablename__ = "tt_contract_evidence"
    id = Column(Integer, primary_key=True)
    acceptance_id = Column(BigInteger, ForeignKey("tt_organizer_contract_acceptances.id"), nullable=False, unique=True)
    owner_account_id = Column(Integer, ForeignKey("demo_web_accounts.id"), nullable=False)
    approval_id = Column(Integer, ForeignKey("tt_contract_signing_approvals.id"), nullable=False)
    version = Column(String(40), nullable=False)
    evidence_json = Column(Text, nullable=False)
    evidence_sha256 = Column(String(64), nullable=False)
    pdf_bytes = Column(LargeBinary, nullable=False)
    pdf_sha256 = Column(String(64), nullable=False)
    __table_args__ = (UniqueConstraint("owner_account_id", "version", name="uq_contract_evidence_owner_version"),)

def digest(value):
    return hashlib.sha256(value.encode("utf-8") if isinstance(value, str) else value).hexdigest()

def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))

def active_release(cs, en):
    return bool(os.getenv("TT_ECONTRACT_SIGNING_ENABLED") == "YES"
                and cs and en and cs.version == en.version
                and cs.version == os.getenv("TT_ECONTRACT_APPROVED_VERSION")
                and cs.sha256 == os.getenv("TT_ECONTRACT_CS_SHA256")
                and en.sha256 == os.getenv("TT_ECONTRACT_EN_SHA256")
                and digest(cs.body) == cs.sha256 and digest(en.body) == en.sha256
                and len(cs.body.encode("utf-8")) <= 150000 and len(en.body.encode("utf-8")) <= 150000)

def approved_identity(approval, account, profile, cs, en):
    if not approval or approval.revoked_at or not profile or not account or not cs or not en:
        return None
    if not approval.reviewed_at:
        return None
    reviewed = approval.reviewed_at
    if reviewed.tzinfo is None:
        reviewed = reviewed.replace(tzinfo=timezone.utc)
    if reviewed > datetime.now(timezone.utc):
        return None
    if (approval.owner_account_id != account.id or approval.signer_account_id != account.id
        or approval.reviewer_account_id == account.id or approval.version != cs.version
        or approval.cs_sha256 != cs.sha256 or approval.en_sha256 != en.sha256):
        return None
    try:
        ident = json.loads(approval.identity_json)
        required = ("seller_name", "seller_ico", "seller_address", "signer_name", "signer_email",
                    "authority_reference", "operator_name", "operator_ico", "operator_address",
                    "operator_offer_reference")
        if not isinstance(ident, dict) or set(ident) != set(required):
            return None
        if any(not isinstance(ident[k], str) or not ident[k].strip() or len(ident[k]) > 500 for k in required):
            return None
        if (ident["seller_name"] != profile.legal_name or ident["seller_ico"] != profile.ico
            or ident["signer_name"] != (account.first_name + " " + account.last_name)
            or ident["signer_email"] != account.email or ident["seller_ico"] == ident["operator_ico"]):
            return None
        return ident
    except (ValueError, TypeError, AttributeError):
        return None

def evidence_valid(row):
    return bool(row and digest(row.evidence_json) == row.evidence_sha256
                and digest(bytes(row.pdf_bytes)) == row.pdf_sha256)

def make_pdf(snapshot, cs_body, en_body):
    from demo_finance_documents import _fonts, _paragraph
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.pagesizes import A4
    from reportlab.platypus import SimpleDocTemplate, Spacer, PageBreak
    _fonts()
    regular = ParagraphStyle("agreement", fontName="TT-DejaVu", fontSize=9, leading=13, splitLongWords=True)
    heading = ParagraphStyle("agreement-heading", fontName="TT-DejaVu-Bold", fontSize=13, leading=17)
    story = [_paragraph("TicketTreat — potvrzení elektronického přijetí / electronic acceptance evidence", heading),
             _paragraph("Prosté elektronické přijetí s MFA; nejde o kvalifikovaný elektronický podpis ani časové razítko. / Not a qualified signature or timestamp.", regular)]
    for key, value in snapshot.items():
        story.append(_paragraph(key + ": " + (canonical(value) if isinstance(value, dict) else str(value)), regular))
        story.append(Spacer(1, 4))
    for title, body in (("České znění / Czech text", cs_body), ("English text / Anglické znění", en_body)):
        story.extend([PageBreak(), _paragraph(title, heading)])
        for line in body.splitlines():
            story.append(_paragraph(line or " ", regular))
            story.append(Spacer(1, 3))
    out = io.BytesIO()
    SimpleDocTemplate(out, pagesize=A4, title="TicketTreat electronic acceptance evidence", author="TicketTreat").build(story)
    data = out.getvalue()
    if not data.startswith(b"%PDF-") or len(data) > 2000000:
        raise ValueError("contract_pdf_invalid")
    return data
