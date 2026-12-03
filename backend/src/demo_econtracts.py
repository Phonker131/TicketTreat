"""Evidence-backed private B2B electronic acceptance (not QES)."""
import hashlib
import hmac
import re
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
    seal_key_id = Column(String(40), nullable=False)
    seal_hmac = Column(String(64), nullable=False)
    __table_args__ = (UniqueConstraint("owner_account_id", "version", name="uq_contract_evidence_owner_version"),)

def digest(value):
    return hashlib.sha256(value.encode("utf-8") if isinstance(value, str) else value).hexdigest()

def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))

def approved_release(cs, en):
    return bool(cs and en and cs.version == en.version
                and cs.version == os.getenv("TT_ECONTRACT_APPROVED_VERSION")
                and cs.sha256 == os.getenv("TT_ECONTRACT_CS_SHA256")
                and en.sha256 == os.getenv("TT_ECONTRACT_EN_SHA256")
                and digest(cs.body) == cs.sha256 and digest(en.body) == en.sha256
                and len(cs.body.encode("utf-8")) <= 150000 and len(en.body.encode("utf-8")) <= 150000)

def active_release(cs, en):
    return os.getenv("TT_ECONTRACT_SIGNING_ENABLED") == "YES" and approved_release(cs, en)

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
                    "operator_offer_reference", "material_terms_cs", "material_terms_en")
        if not isinstance(ident, dict) or set(ident) != set(required):
            return None
        if any(not isinstance(ident[k], str) or not ident[k].strip() or len(ident[k]) > (4000 if k.startswith("material_terms_") else 500) for k in required):
            return None
        if (ident["seller_name"] != profile.legal_name or ident["seller_ico"] != profile.ico
            or ident["signer_name"] != (account.first_name + " " + account.last_name)
            or ident["signer_email"] != account.email or ident["seller_ico"] == ident["operator_ico"]):
            return None
        return ident
    except (ValueError, TypeError, AttributeError):
        return None

def seal_key(key_id):
    # Keyring lives outside the database; keep retired verification keys until
    # their approved archival period expires. Never log key material.
    if not isinstance(key_id, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,40}", key_id):
        return None
    try:
        ring = json.loads(os.getenv("TT_ECONTRACT_EVIDENCE_KEYS_JSON", "{}"))
        value = ring.get(key_id) if isinstance(ring, dict) else None
        if not isinstance(value, str) or not re.fullmatch(r"[0-9a-fA-F]{64}", value):
            return None
        return bytes.fromhex(value)
    except (ValueError, TypeError):
        return None

def current_seal_key_id():
    key_id = os.getenv("TT_ECONTRACT_EVIDENCE_KEY_ID", "")
    return key_id if seal_key(key_id) else None

def seal_for(row):
    key = seal_key(row.seal_key_id)
    if not key:
        raise ValueError("contract_archive_key_unavailable")
    material = canonical({"domain":"tickettreat-contract-evidence-v1",
        "acceptance_id":row.acceptance_id,"owner_account_id":row.owner_account_id,
        "approval_id":row.approval_id,"version":row.version,
        "evidence_sha256":row.evidence_sha256,"pdf_sha256":row.pdf_sha256,
        "key_id":row.seal_key_id})
    return hmac.new(key, material.encode("utf-8"), hashlib.sha256).hexdigest()

def evidence_valid(row):
    try:
        return bool(row and digest(row.evidence_json) == row.evidence_sha256
                    and digest(bytes(row.pdf_bytes)) == row.pdf_sha256
                    and hmac.compare_digest(seal_for(row), row.seal_hmac))
    except (ValueError, TypeError, AttributeError):
        return False

def bound_evidence(row, acceptance, approval, cs, en):
    if not evidence_valid(row) or not acceptance or not approval or not cs or not en:
        return False
    try:
        data = json.loads(row.evidence_json)
        return bool(row.acceptance_id == acceptance.id and row.owner_account_id == acceptance.owner_account_id
            and row.approval_id == approval.id and row.version == cs.version == en.version
            and acceptance.contract_id == cs.id and acceptance.contract_sha256 == cs.sha256
            and acceptance.signature_method == METHOD and acceptance.signer_account_id == approval.signer_account_id
            and data["acceptance_id"] == acceptance.id and data["approval_id"] == approval.id
            and data["owner_account_id"] == row.owner_account_id
            and data["signer_account_id"] == acceptance.signer_account_id
            and data["version"] == row.version and data["cs_sha256"] == cs.sha256 and data["en_sha256"] == en.sha256
            and data["identity"] == json.loads(approval.identity_json)
            and data["method"] == METHOD and data["declaration"] == DECLARATION[data["language"]]
            and data["confirmed_authority"] is True and data["confirmed_terms"] is True
            and digest(data["body_cs"]) == cs.sha256 and digest(data["body_en"]) == en.sha256)
    except (ValueError, KeyError, TypeError, AttributeError):
        return False

def operator_matches(identity):
    """Stop new signing if the actual operator changed since the approved offer."""
    return bool(identity and all(os.getenv(env, "").strip()
                and identity.get(field) == os.getenv(env, "").strip()
                for field, env in (("operator_name", "TT_ECONTRACT_OPERATOR_NAME"),
                                   ("operator_ico", "TT_ECONTRACT_OPERATOR_ICO"),
                                   ("operator_address", "TT_ECONTRACT_OPERATOR_ADDRESS"))))

def delivery_enabled():
    from demo_email import configured
    return os.getenv("TT_ECONTRACT_EMAIL_APPROVED") == "YES" and configured()

def queue_contract_copy(db, row, identity, language):
    from demo_email import queue_email, EmailOutbox
    if not delivery_enabled():
        raise ValueError("contract_delivery_not_configured")
    key = f"contract-copy:{row.id}"
    queue_email(db, kind="contract_copy", event_key=key,
                recipient=identity["signer_email"], language=language)
    db.flush()
    if not db.query(EmailOutbox.id).filter_by(event_key=key).first():
        raise ValueError("contract_copy_not_queued")

def render_contract_copy(row, db):
    import base64
    from demo_accounts import WebAccount, _verified_email
    # notice_id is a foreign key to demo_event_notices, not to the evidence table.
    # Parse only the server-generated canonical event key; no client-supplied link.
    match = re.fullmatch(r"contract-copy:([1-9][0-9]{0,9})", row.event_key or "")
    if not delivery_enabled() or row.kind != "contract_copy" or not match or row.notice_id is not None:
        return None
    evidence = db.get(ContractEvidence, int(match.group(1)))
    if not evidence_valid(evidence):
        return None
    data = json.loads(evidence.evidence_json)
    account = db.get(WebAccount, evidence.owner_account_id)
    # Never redirect an executed document to an updated or unverified address.
    if not account or not _verified_email(db, account.id) or not account.email:
        return None
    original = data["identity"]["signer_email"]
    if original.casefold() != row.recipient.casefold() or account.email.casefold() != original.casefold():
        return None
    cs = row.language == "cs"
    subject = "TicketTreat — potvrzení uzavření smlouvy" if cs else "TicketTreat — agreement acceptance confirmation"
    message = ("V příloze je neměnná kopie smlouvy a potvrzení přijetí. Uložte ji. "
               "Pokud nemáte přístup k účtu, kontaktujte podporu a ověřte totožnost a oprávnění."
               if cs else "Attached is the agreement and acceptance evidence. Save your copy. "
               "If you lose account access, contact support for identity and authority verification.")
    return {"from": os.environ["EMAIL_FROM"].strip(), "to": [row.recipient],
            "subject": subject, "text": message + "\nhttps://tickettreat.eu/support",
            "attachments": [{"filename": f"tickettreat-agreement-{evidence.id}.pdf",
                             "content": base64.b64encode(bytes(evidence.pdf_bytes)).decode("ascii")}]}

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
        if key == "identity":
            for label, item in value.items():
                if label not in {"authority_reference", "operator_offer_reference"}:
                    story.append(_paragraph(label + ": " + item, regular))
        elif key not in {"reviewer_account_id", "request_id", "owner_account_id", "signer_account_id"}:
            story.append(_paragraph(key + ": " + str(value), regular))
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
