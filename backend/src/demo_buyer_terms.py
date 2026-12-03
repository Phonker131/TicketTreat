"""Release-pinned consumer information and immutable purchase evidence.
No legal texts or approvals are seeded. Live requires explicit approval.
"""
import base64
import hashlib
import json
import os
import re
from demo_stripe_payments import aware

def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))

def digest(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()

def required(mode):
    return mode == "live" or (mode == "test" and os.getenv("TT_BUYER_TERMS_TEST_REQUIRED") == "YES")

def release(mode, event_id):
    if not required(mode):
        return None
    prefix = "TT_BUYER_TERMS_" if mode == "live" else "TT_BUYER_TEST_TERMS_"
    if os.getenv(prefix+"APPROVED") != "YES" or os.getenv(prefix+"EVENT_ID") != str(event_id):
        return None
    if mode == "live" and os.getenv(prefix+"DELIVERY_APPROVED") != "YES":
        return None
    version = os.getenv(prefix+"VERSION", "")
    if not re.fullmatch(r"[a-zA-Z0-9._-]{1,40}", version):
        return None
    terms = {}
    for language in ("cs", "en"):
        body = os.getenv(prefix+language.upper()+"_BODY", "")
        checksum = os.getenv(prefix+language.upper()+"_SHA256", "")
        if not body.strip() or len(body.encode("utf-8")) > 100000 or digest(body) != checksum:
            return None
        terms[language] = {"body":body,"sha256":checksum}
    return {"version":version,"terms":terms,"test_only":mode != "live"}

def event_snapshot(event, normalized_start):
    return {"event_id":event.id, "title":event.title, "location":event.location or "",
            "starts_at":aware(normalized_start).isoformat()}

def quote(released, event, normalized_start, seller, minor, currency):
    if not released or not event or not seller or not event.location or not normalized_start:
        return None
    value = {"release":released,"event":event_snapshot(event, normalized_start),
             "seller":seller,"amount_minor":minor,"currency":currency}
    return {**value,"quote_sha256":digest(canonical(value))}

def verified_buyer_email(db, guest):
    from demo_accounts import WebAccount
    from demo_account_recovery import email_is_verified
    account = db.query(WebAccount).filter_by(guest_id=guest.id).first()
    if not account or not account.email or not getattr(guest,"email",None) or account.email.lower() != guest.email.lower():
        return None
    return account.email.strip().lower() if email_is_verified(db, account.id) else None

def accepted_snapshot(offer, language, buyer_email, now):
    return canonical({"offer":offer,"language":"cs" if language=="cs" else "en",
                      "accepted_at_utc":aware(now).isoformat(),"email_sha256":digest(buyer_email),
                      "declaration":"buyer_reviewed_purchase_terms_v1"})

def parse_snapshot(row):
    try:
        data=json.loads(row.buyer_terms_snapshot_json or "null")
        if not isinstance(data,dict):
            return None
        offer=data["offer"]
        checksum=offer["quote_sha256"]
        if digest(canonical({k:v for k,v in offer.items() if k!="quote_sha256"})) != checksum:
            return None
        if offer["event"]["event_id"] != row.event_id or offer["amount_minor"] != row.amount_minor or offer["currency"] != row.currency:
            return None
        if set(offer["release"]["terms"]) != {"cs","en"} or data["language"] not in {"cs","en"} or data["declaration"] != "buyer_reviewed_purchase_terms_v1":
            return None
        for term in offer["release"]["terms"].values():
            if digest(term["body"]) != term["sha256"]:
                return None
        return data
    except (ValueError,TypeError,KeyError,AttributeError):
        return None

def copy_text(row):
    data=parse_snapshot(row)
    if not data:
        return None
    offer=data["offer"]
    locale=data["language"]
    term=offer["release"]["terms"][locale]
    heading="TEST / NEPLATNÝ TESTOVACÍ DOKLAD\n" if offer["release"]["test_only"] else ""
    return heading + ("TicketTreat — potvrzení objednávky / purchase record\n"
        + "Reference: "+row.attempt_id+"\n"
        + "Seller / Prodávající: "+canonical(offer["seller"])+"\n"
        + "Event / Akce: "+canonical(offer["event"])+"\n"
        + "Total / Celkem: "+f"{row.amount_minor//100}.{row.amount_minor%100:02d} {row.currency}"+"\n"
        + "Acceptance / Přijetí: "+data["accepted_at_utc"]+"\n"
        + "Version: "+offer["release"]["version"]+"\nSHA-256: "+term["sha256"]+"\n"
        + "Payment received; ticket status must be checked separately. / Platba přijata; stav vstupenky ověřte samostatně.\n\n"
        + term["body"]+"\n")

def queue_copy(db, row, guest):
    from demo_email import queue_email
    data=parse_snapshot(row)
    if not data or not guest:
        return
    email=verified_buyer_email(db,guest)
    if not email or digest(email)!=data["email_sha256"]:
        return
    queue_email(db,kind="buyer_contract_copy",event_key="buyer-contract:"+row.attempt_id,
                recipient=email,guest_id=row.guest_id,language=data["language"])

def render_copy(outbox,db):
    from demo_stripe_payments import StripeCheckoutAttempt
    from main import DemoGuest
    from demo_finance import FinanceLedgerEntry
    match=re.fullmatch(r"buyer-contract:([a-f0-9]{32})",outbox.event_key or "")
    if not match or outbox.kind!="buyer_contract_copy":
        return None
    row=db.get(StripeCheckoutAttempt,match.group(1))
    if not row or row.guest_id!=outbox.guest_id or row.status not in {"paid","refunded","needs_review"}:
        return None
    if not db.query(FinanceLedgerEntry.id).filter_by(owner_account_id=row.owner_account_id,category="sale",order_reference=row.attempt_id).first():
        return None
    data=parse_snapshot(row)
    guest=db.get(DemoGuest,row.guest_id)
    email=verified_buyer_email(db,guest) if guest else None
    if not data or not email or email!=outbox.recipient or digest(email)!=data["email_sha256"]:
        return None
    body=copy_text(row)
    if not body:
        return None
    return {"from":os.environ["EMAIL_FROM"].strip(),"to":[email],
            "subject":"TicketTreat — potvrzení nákupu / purchase record",
            "text":"Doklad o nákupu je v příloze. / Your purchase record is attached. Contact the identified seller for claims. This is not a VAT invoice.",
            "attachments":[{"filename":"tickettreat-purchase-"+row.attempt_id+".txt",
                            "content":base64.b64encode(body.encode("utf-8")).decode("ascii")}]}
