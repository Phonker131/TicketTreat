"""Private organizer application metadata, validation and transactional notices."""
from __future__ import annotations
import json
import os
from datetime import timezone
from typing import Literal
from urllib.parse import urlsplit
from pydantic import BaseModel, ConfigDict, Field, StrictBool, field_validator, model_validator

ApplicationField = Literal["project_name","organizer_type","website","description","city","ticket_type"]

class ApplicationDetails(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    project_name: str = Field(min_length=2,max_length=120)
    organizer_type: Literal["individual","artist","company","self_employed","student","nonprofit","agency","other"]
    website: str = Field(default="",max_length=500)
    description: str = Field(min_length=15,max_length=1500)
    city: str = Field(min_length=2,max_length=100)
    ticket_type: Literal["free","paid","both"]
    truthful: StrictBool
    language: Literal["cs","en"] = "en"

    @field_validator("truthful")
    @classmethod
    def confirm(cls,value):
        if not value:
            raise ValueError("confirmation_required")
        return value

    @field_validator("website")
    @classmethod
    def valid_website(cls,value):
        if not value:
            return value
        try:
            url=urlsplit(value)
            if (url.scheme not in {"http","https"} or not url.hostname or
                url.username or url.password or any(c.isspace() or ord(c)<32 for c in value)):
                raise ValueError("invalid_website")
        except ValueError:
            raise ValueError("invalid_website")
        return value

POLICY_VERSION = "2026-12-03-v0.1"
FormatCategory = Literal["community","themed","music_themed","borderline","excluded","unknown"]
ReasonCode = Literal["format","verification","compliance"]

class OrganizerDecision(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    approve: StrictBool
    format_category: FormatCategory
    reason_code: ReasonCode | None = None
    reason: str = Field(min_length=12,max_length=500)
    revision: str = Field(pattern=r"^[0-9]{1,20}$")
    language: Literal["cs","en"]

    @model_validator(mode="after")
    def consistent(self):
        if self.approve:
            if self.reason_code is not None or self.format_category in {"excluded","unknown"}:
                raise ValueError("format_not_eligible_for_approval")
        elif self.reason_code is None or (self.reason_code=="format" and self.format_category!="excluded"):
            raise ValueError("rejection_reason_required_or_inconsistent")
        if any(ord(c)<32 and c not in "\n\t" for c in self.reason):
            raise ValueError("invalid_reason")
        return self

def revision(row):
    return str(_stamp(row.application_updated_at or row.created_at))

def decision_data(row):
    return json.loads(row.decision_json) if row is not None and getattr(row,"decision_json",None) else None

def pending_review(row):
    return json.loads(row.pending_review_json) if row is not None and getattr(row,"pending_review_json",None) else None

def decision_snapshot(payload):
    return {"policy_version":POLICY_VERSION,"format_category":payload.format_category,
            "reason_code":payload.reason_code,"reason":payload.reason,"language":payload.language}

def review_transition(row,payload,admin_id):
    """Return whether a distinct second reviewer is required; do not alter roles."""
    first=pending_review(row)
    if first:
        if first["reviewer_id"]==admin_id:
            raise ValueError("independent_reviewer_required")
        # A distinct reviewer may disagree and issue a reasoned rejection.
        if not payload.approve:
            return False
        if payload.format_category!="borderline":
            raise ValueError("borderline_review_requires_resolution")
        if first["decision"]!=decision_snapshot(payload):
            raise ValueError("borderline_review_changed")
        return False
    return bool(payload.approve and payload.format_category=="borderline")

class InformationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    fields: list[ApplicationField] = Field(min_length=1,max_length=6)

def application_details(row):
    return json.loads(row.details_json) if row is not None and row.details_json is not None else None

def application_state(row):
    return {"status":row.status if row else "none",
            "legacy":bool(row is not None and row.details_json is None),
            "details":application_details(row),
            "requested_fields":json.loads(row.requested_fields_json) if row is not None and row.requested_fields_json else [],
            "decision":decision_data(row) if row and row.status=="rejected" else None,
            "second_review_pending":bool(pending_review(row)),
            "revision":revision(row) if row and hasattr(row,"created_at") else None}

def _stamp(value):
    if value.tzinfo is None:
        value=value.replace(tzinfo=timezone.utc)
    return int(value.timestamp()*1000000)

def queue_application_notice(db,row,account):
    from demo_email import queue_email
    if row.application_updated_at is None or (row.details_json is None and not decision_data(row)):
        return
    locale=(decision_data(row) or {}).get("language") or (application_details(row) or {}).get("language","en")
    queue_email(db,kind="organizer_application_notice",
        event_key=f"organizer-application:{account.id}:{row.status}:{_stamp(row.application_updated_at)}",
        recipient=account.email,language=locale)

def render_application_notice(row,db):
    from demo_roles import OrganizerApplication
    from demo_accounts import WebAccount
    from demo_account_bans import active_ban
    from demo_account_recovery import email_is_verified
    from demo_email import COPY,email_shell
    try:
        prefix,account_id,status,stamp=row.event_key.split(":")
        if prefix!="organizer-application":
            return None
        account_id,stamp=int(account_id),int(stamp)
    except (ValueError,AttributeError):
        return None
    app=db.get(OrganizerApplication,account_id)
    account=db.get(WebAccount,account_id)
    if (app is None or (app.details_json is None and not decision_data(app)) or app.application_updated_at is None
        or app.status!=status or _stamp(app.application_updated_at)!=stamp
        or account is None or not account.email or account.email.casefold()!=row.recipient.casefold()
        or active_ban(db,account_id) or not email_is_verified(db,account_id)):
        return None
    locale="cs" if row.language=="cs" else "en"
    copy={
      "en":{"pending":("Application received","Thank you. We will review your organizer application."),
            "needs_info":("Please update your organizer application","We need a little more information about your project. Sign in to view the requested fields."),
            "approved":("Organizer application approved","Your organizer account is approved. Sign in to configure your account."),
            "rejected":("Organizer application decision","Your organizer application was not approved. Sign in to view its status.")},
      "cs":{"pending":("Žádost přijata","Děkujeme. Vaši žádost pořadatele posoudíme."),
            "needs_info":("Doplňte prosím žádost pořadatele","Potřebujeme více informací o vašem projektu. Přihlaste se a zobrazte požadované údaje."),
            "approved":("Žádost pořadatele schválena","Vaše žádost byla schválena. Přihlaste se a nastavte svůj účet."),
            "rejected":("Rozhodnutí o žádosti pořadatele","Vaše žádost nebyla schválena. Přihlaste se a zobrazte její stav.")}}
    if status not in copy[locale]:
        return None
    title,lead=copy[locale][status]
    decision=decision_data(app)
    if status=="rejected" and decision:
        lead += ("\n\nDůvod: " if locale=="cs" else "\n\nReason: ") + decision["reason"]
        lead += ("\nPokud chcete požádat o přezkum, kontaktujte podporu na https://tickettreat.eu/support. Při jiném formátu akce nebo změně okolností můžete podat novou žádost."
                 if locale=="cs" else "\nTo request a review, contact support at https://tickettreat.eu/support. You can submit a new application for a different event format or changed circumstances.")
    link="https://tickettreat.eu/organizer/apply"
    button="Zobrazit žádost" if locale=="cs" else "View application"
    return {"from":os.environ["EMAIL_FROM"].strip(),"to":[row.recipient],
            "subject":"TicketTreat: "+title,"text":f"{title}\n\n{lead}\n{link}",
            "html":email_shell(title,lead,"",link,button,"",COPY[locale]["footer"],locale)}
