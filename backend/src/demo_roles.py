# TICKETTREAT CRITICAL — OWNER REVIEW REQUIRED
# Global-admin/organizer permissions, scope checks and check-in locking. Never replace server-side authorization with UI-only checks.
# Do not change this file casually. Open a PR and request @Phonker131 review;
# run security/DB integration tests and document migration or rollback impact.
# See docs/CRITICAL_CODE_AREAS.md (comments alone do not enforce access).
"""Web organizer and global-admin access control.

Global admins MUST be explicitly granted by immutable website account IDs
via GLOBAL_ADMIN_ACCOUNT_IDS. Email alone is NOT proof of identity.
"""
from __future__ import annotations
from demo_client_ip import source_ip as authenticated_client_ip
from demo_security_mode import security_enabled
import csv
import json
import base64
from urllib.parse import urlsplit
import hashlib
import hmac
import io
import os
from datetime import datetime, timezone, timedelta
from decimal import Decimal
from typing import Annotated, Any
from fastapi import Depends, Header, HTTPException, Request
from fastapi.responses import Response
from pydantic import AfterValidator, BaseModel, Field
from sqlalchemy import Column, DateTime, ForeignKey, Integer, LargeBinary, String, Text, UniqueConstraint, Boolean, func
from sqlalchemy.orm import Session
from db.base import Base
from demo_account_bans import (AccountBanAction, PermanentAccountBan, active_ban,
                               active_bans_for, permanent_ban)
from demo_event_categories import DEFAULTS, catalog, install_categories
from demo_geography import DemoEventPlace, place_dict, save_place
from demo_accounts import WebAccount, WebSession, token_hash, safe_csv
from demo_auth_security import guard_rate, record_rate
from demo_publication import EventPublication, state as publication_state, set_publication
from demo_organizer_application_details import (ApplicationDetails, InformationRequest, OrganizerDecision, application_details,
    queue_application_notice, application_state, revision, decision_snapshot)

class WebAccountRole(Base):
    __tablename__ = "demo_web_account_roles"
    account_id = Column(Integer, primary_key=True)
    role = Column(String(20), nullable=False, default="participant")
    created_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))

class OrganizerApplication(Base):
    __tablename__ = "demo_organizer_applications"
    account_id = Column(Integer, primary_key=True)
    status = Column(String(24), nullable=False, default="pending")
    created_at = Column(DateTime(timezone=True), nullable=False,
                        default=lambda: datetime.now(timezone.utc))
    decided_at = Column(DateTime(timezone=True), nullable=True)
    decided_by = Column(Integer, nullable=True)
    # NULL permanently identifies applications created before the new form.
    details_json = Column(Text, nullable=True)
    requested_fields_json = Column(Text, nullable=True)
    application_updated_at = Column(DateTime(timezone=True), nullable=True)
    decision_json = Column(Text, nullable=True)
    pending_review_json = Column(Text, nullable=True)


class OrganizerApplicationReview(Base):
    __tablename__ = "demo_organizer_application_reviews"
    id = Column(Integer, primary_key=True)
    account_id = Column(Integer, ForeignKey("demo_organizer_applications.account_id", ondelete="CASCADE"), nullable=False, index=True)
    reviewer_id = Column(Integer, nullable=False)
    outcome = Column(String(24), nullable=False)
    decision_json = Column(Text, nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False)


class GlobalAdminBinding(Base):
    """Explicit server-authorized global-admin grants tied to an account and email.

    The email allowlist is permanent Railway configuration. Recreating a deleted
    account requires proving knowledge of the separate recovery key again.
    """
    __tablename__ = "demo_global_admin_bindings"
    email = Column(String(255), primary_key=True)
    account_id = Column(Integer, nullable=False, index=True)
    claimed_at = Column(
        DateTime(timezone=True), nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )


class GlobalAdminDelegation(Base):
    """Audited global-admin grant bound to one *verified* immutable account.

    Neither a matching email nor an unverified signup can claim this grant.
    The granting admin must pass existing privileged MFA checks.
    """
    __tablename__ = "demo_global_admin_delegations"
    account_id = Column(Integer, primary_key=True)
    email = Column(String(255), nullable=False)
    granted_by = Column(Integer, nullable=False)
    granted_at = Column(DateTime(timezone=True), nullable=False,
                        default=lambda: datetime.now(timezone.utc))
    revoked_at = Column(DateTime(timezone=True), nullable=True)


class EventOwnership(Base):
    __tablename__ = "demo_event_ownership"
    event_id = Column(Integer, primary_key=True)
    owner_account_id = Column(Integer, nullable=False, index=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))

class EventModerationLog(Base):
    __tablename__ = "demo_event_moderation_log"
    id = Column(Integer, primary_key=True)
    event_id = Column(Integer, nullable=False, index=True)
    actor_account_id = Column(Integer, nullable=False)
    action = Column(String(30), nullable=False)
    details = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))

class EventMedia(Base):
    """Curated external photo/video links; use object storage for actual uploads."""
    __tablename__ = "demo_event_media"
    event_id = Column(Integer, primary_key=True)
    gallery_json = Column(Text, nullable=False, default="[]")
    video_url = Column(String(2048), nullable=True)


class EventDetails(Base):
    """Organizer-set venue website and discovery tags (the home page moods)."""
    __tablename__ = "demo_event_details"
    event_id = Column(Integer, ForeignKey("events.id", ondelete="CASCADE"), primary_key=True, autoincrement=False)
    venue_url = Column(String(2048), nullable=True)
    organizer_url = Column(String(2048), nullable=True)
    tags_json = Column(Text, nullable=False, default="[]", server_default="[]")


# Mirrors the mood filter on the home page; the frontend falls back to keyword
# matching for events whose organizer has not picked a tag yet.
EVENT_TAGS = tuple(DEFAULTS)


def validate_venue_url(venue_url):
    if not venue_url:
        return venue_url
    if len(venue_url) > 2048 or "\\" in venue_url or any(
        char.isspace() or ord(char) < 32 or ord(char) == 127 for char in venue_url
    ):
        raise HTTPException(status_code=422, detail="invalid_venue_url")
    try:
        parsed = urlsplit(venue_url)
        hostname = parsed.hostname
        # urllib validates the numeric port and its range on access.
        _ = parsed.port
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="invalid_venue_url") from exc
    if parsed.scheme != "https" or not hostname or parsed.username is not None:
        raise HTTPException(status_code=422, detail="invalid_venue_url")
    return venue_url


VenueUrl = Annotated[str, AfterValidator(validate_venue_url)]

def validate_organizer_url(value):
    try:
        return validate_venue_url(value)
    except HTTPException as exc:
        raise HTTPException(422, "invalid_organizer_url") from exc

OrganizerUrl = Annotated[str, AfterValidator(validate_organizer_url)]


def normalize_tags(tags, allowed=EVENT_TAGS):
    if tags is None:
        return None
    normalized = []
    for tag in tags:
        value = str(tag).strip().lower()
        if value not in allowed:
            raise HTTPException(status_code=422, detail="invalid_event_tag")
        if value not in normalized:
            normalized.append(value)
    return normalized


def save_details(db, event_id, venue_url=None, tags=None, organizer_url=None):
    if venue_url is None and tags is None and organizer_url is None:
        return
    validate_venue_url(venue_url)
    validate_organizer_url(organizer_url)
    details = db.query(EventDetails).filter(EventDetails.event_id == event_id).first()
    if details is None:
        details = EventDetails(event_id=event_id)
        db.add(details)
    if venue_url is not None:
        details.venue_url = venue_url.strip() or None
    if organizer_url is not None:
        details.organizer_url = organizer_url.strip() or None
    if tags is not None:
        details.tags_json = json.dumps(tags)


def details_dict(db, event_id) -> dict:
    details = db.query(EventDetails).filter(EventDetails.event_id == event_id).first()
    tags = []
    if details and details.tags_json:
        try:
            tags = [tag for tag in json.loads(details.tags_json) if isinstance(tag, str)]
        except ValueError:
            tags = []
    return {"venue_url": details.venue_url if details else None, "organizer_url": details.organizer_url if details else None, "tags": tags}


class EventGalleryImage(Base):
    """Bounded gallery storage for early pilots (up to eight images/event).

    For larger media traffic move these objects to dedicated image storage.
    """
    __tablename__ = "demo_event_gallery_images"
    id = Column(Integer, primary_key=True)
    event_id = Column(Integer, nullable=False, index=True)
    content_type = Column(String(32), nullable=False)
    image_bytes = Column(LargeBinary, nullable=True)
    object_key = Column(String(255),nullable=True)
    position = Column(Integer, nullable=False, default=0)
    is_cover = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime(timezone=True), nullable=False,
                        default=lambda: datetime.now(timezone.utc))


class GallerySort(BaseModel):
    ordered_ids: list[int] = Field(min_length=1,max_length=8)
    cover_id: int | None = None


class GalleryLinkRemoval(BaseModel):
    url: str = Field(min_length=1, max_length=2048)


class GalleryUpload(BaseModel):
    data_url: str = Field(min_length=40,max_length=2900000)


def validate_media_urls(gallery_urls, video_url):
    if gallery_urls is not None:
        if len(gallery_urls) > 8:
            raise HTTPException(status_code=422, detail="maximum_eight_gallery_images")
        for url in gallery_urls:
            if len(url) > 2048 or urlsplit(url).scheme != "https" or not urlsplit(url).netloc or "@" in urlsplit(url).netloc:
                raise HTTPException(status_code=422, detail="invalid_gallery_url")
    if video_url is not None and video_url:
        parsed = urlsplit(video_url)
        if len(video_url) > 2048 or parsed.scheme != "https" or not parsed.hostname or parsed.hostname.lower() not in {"youtube.com","www.youtube.com","youtu.be","www.youtu.be","vimeo.com","www.vimeo.com"}:
            raise HTTPException(status_code=422, detail="invalid_video_url")


def save_media(db, event_id, gallery_urls=None, video_url=None):
    if gallery_urls is None and video_url is None:
        return
    validate_media_urls(gallery_urls, video_url)
    media = db.query(EventMedia).filter(EventMedia.event_id == event_id).first()
    if media is None:
        media = EventMedia(event_id=event_id)
        db.add(media)
    if gallery_urls is not None:
        media.gallery_json = json.dumps(gallery_urls, ensure_ascii=False)
    if video_url is not None:
        media.video_url = video_url or None


class CreateManageEvent(BaseModel):
    visibility: str = Field(default="public",pattern="^(public|link_only)$")
    organization_account_id: int | None = Field(default=None, gt=0)
    country_code: str = Field(default="CZ", min_length=2, max_length=2)
    city: str = Field(default="", max_length=100)
    title: str = Field(min_length=1, max_length=255)
    organizer: str | None = None
    location: str | None = None
    description: str | None = None
    max_participants: int | None = Field(default=None, ge=1)
    price: Decimal = Field(default=Decimal("0"), ge=0)
    payment_instructions: str = Field(default="", max_length=2000)
    currency: str = "CZK"
    starts_at: datetime
    languages: list[str] = Field(min_length=1)
    poster_data_url: str | None = Field(default=None, max_length=5700000)
    gallery_urls: list[str] = Field(default_factory=list)
    video_url: str | None = None
    venue_url: VenueUrl | None = None
    organizer_url: OrganizerUrl | None = None
    tags: list[str] = Field(default_factory=list)
    reminder_minutes: list[int] = Field(default_factory=lambda: [10080, 1440, 180], min_length=1, max_length=4)
    reminder_text: str = Field(default="Your TicketTreat event starts soon.", max_length=1000)

class UpdateManageEvent(BaseModel):
    country_code: str | None = Field(default=None, max_length=2)
    city: str | None = Field(default=None, max_length=100)
    title: str | None = Field(default=None, min_length=1, max_length=255)
    organizer: str | None = None
    location: str | None = None
    description: str | None = None
    max_participants: int | None = Field(default=None, ge=1)
    price: Decimal | None = Field(default=None, ge=0)
    payment_instructions: str | None = Field(default=None,max_length=2000)
    currency: str | None = None
    starts_at: datetime | None = None
    languages: list[str] | None = None
    poster_data_url: str | None = Field(default=None, max_length=5700000)
    gallery_urls: list[str] | None = None
    video_url: str | None = None
    venue_url: VenueUrl | None = None
    organizer_url: OrganizerUrl | None = None
    tags: list[str] | None = None
    reminder_text: str | None = Field(default=None, max_length=1000)

class EventVisibilityUpdate(BaseModel):
    visibility: str = Field(pattern="^(public|link_only)$")


class PublicationUpdate(BaseModel):
    status: str = Field(pattern="^(draft|published|scheduled)$")
    publish_at: datetime | None = None


class EventDuplicateOptions(BaseModel):
    starts_at: datetime | None = None


class CancelManageEvent(BaseModel):
    reason: str = Field(min_length=8, max_length=1000)

class AssignOwner(BaseModel):
    owner_account_id: int = Field(gt=0)


class GlobalAdminClaim(BaseModel):
    recovery_key: str = Field(min_length=24, max_length=256)

LANGUAGES = {"en","cs","ru","uk"}
CURRENCIES = {"CZK","EUR","USD"}

def global_admin_ids() -> set[int]:
    result = set()
    for piece in os.getenv("GLOBAL_ADMIN_ACCOUNT_IDS","").split(","):
        item = piece.strip()
        if item.isdecimal():
            result.add(int(item))
    return result

def permanent_global_admin_emails() -> set[str]:
    """Email is an eligibility filter, NEVER sufficient authorization."""
    return {
        addr.strip().casefold()
        for addr in os.getenv("GLOBAL_ADMIN_EMAILS", "").split(",")
        if addr.strip() and "@" in addr
    }


def role_for(db: Session, account: WebAccount) -> str:
    # Telegram-first users are participants until they independently verify
    # an email. No legacy numeric-ID grant may elevate a passwordless account.
    if not account.email:
        return "participant"
    if account.id in global_admin_ids():
        return "global_admin"
    normalized_email = (account.email or "").strip().casefold()
    delegation = db.get(GlobalAdminDelegation, account.id)
    if (delegation is not None and delegation.revoked_at is None
            and delegation.email == normalized_email):
        from demo_account_recovery import email_is_verified
        if email_is_verified(db, account.id):
            return "global_admin"
    if normalized_email in permanent_global_admin_emails():
        binding = db.query(GlobalAdminBinding).filter(
            GlobalAdminBinding.email == normalized_email,
            GlobalAdminBinding.account_id == account.id,
        ).first()
        if binding is not None:
            return "global_admin"
    record = db.query(WebAccountRole).filter(WebAccountRole.account_id == account.id).first()
    return record.role if record and record.role in {"participant", "organizer"} else "participant"

def require_web_account(
    authorization: str | None = Header(default=None),
    db: Session = Depends(lambda: None),
):
    # Rebound by install() to a proper dependency; placeholder unused.
    raise NotImplementedError

def account_lookup(db: Session, authorization: str | None) -> WebAccount:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="login_required")
    raw = authorization[7:].strip()
    if len(raw) < 30 or len(raw) > 160:
        raise HTTPException(status_code=401, detail="invalid_session")
    row = db.query(WebSession).filter(WebSession.token_hash == token_hash(raw)).first()
    if row is None:
        raise HTTPException(status_code=401, detail="invalid_session")
    exp = row.expires_at
    exp = exp.replace(tzinfo=timezone.utc) if exp.tzinfo is None else exp.astimezone(timezone.utc)
    if exp <= datetime.now(timezone.utc):
        raise HTTPException(status_code=401, detail="session_expired")
    account = db.query(WebAccount).filter(WebAccount.id == row.account_id).first()
    if account is None:
        raise HTTPException(status_code=401, detail="invalid_session")
    from demo_observability import verified_account
    verified_account(account.id)
    from demo_account_bans import require_account_active
    require_account_active(db, account)
    from demo_mfa import require_privileged_mfa
    require_privileged_mfa(db,account,row)
    return account

def ensure_manage(db: Session, account: WebAccount) -> str:
    role = role_for(db, account)
    if role not in {"organizer", "global_admin"}:
        from demo_organizer_teams import member_owners
        if not member_owners(db, account.id):
            raise HTTPException(status_code=403, detail="organizer_role_required")
        # Scoped, accepted team membership enables management but never
        # changes the account's actual role or grants global-admin access.
        role = "organizer"
    # A self-selected organizer role is not sufficient proof of identity.
    # Enforce email ownership before exposing real participant data.
    if security_enabled():
        from demo_account_recovery import email_is_verified
        if not email_is_verified(db, account.id):
            raise HTTPException(status_code=403, detail="email_verification_required")
    return role

def ensure_owner(db: Session, event_id: int, account: WebAccount) -> str:
    role = ensure_manage(db, account)
    if role == "global_admin":
        return role
    from demo_organizer_teams import manageable_owner_ids
    record = db.query(EventOwnership).filter(
        EventOwnership.event_id == event_id,
        EventOwnership.owner_account_id.in_(manageable_owner_ids(db, account.id)),
    ).first()
    if record is None:
        raise HTTPException(status_code=403, detail="event_not_owned")
    return role

def audit(db: Session, event_id: int, actor: int, action: str, details: str = "") -> None:
    db.add(EventModerationLog(
        event_id=event_id, actor_account_id=actor, action=action,
        details=details[:3000],
    ))

def redact_organizer_ticket(ticket: dict[str,Any]) -> dict[str,Any]:
    """Never expose attendance bearer credentials to organizer dashboards.

    The check-in endpoint accepts a QR scanned from the attendee, not a list
    of all ticket secrets. Keep public ticket code and nonsecret status.
    """
    safe=dict(ticket)
    safe.pop("qr_token",None)
    guest=safe.get("guest")
    if isinstance(guest,dict):
        identity=dict(guest)
        identity.pop("access_token",None)
        safe["guest"]=identity
    return safe


def event_data(event, db, main) -> dict[str,Any]:
    data=main.event_to_dict(event,db=db,registered_count=main.get_registered_count(db,event.id))
    owner=db.query(EventOwnership).filter(EventOwnership.event_id==event.id).first()
    data["owner_account_id"]=owner.owner_account_id if owner else None
    setting=main.get_payment_settings(db,event.id)
    data["payment_instructions"]=setting.payment_instructions if setting else ""
    from demo_event_access import organizer_invite_url
    data["invite_url"]=organizer_invite_url(db,event.id)
    return data

def validate_payload(languages: list[str]|None, currency: str|None) -> None:
    if languages is not None and (not languages or any(x not in LANGUAGES for x in languages)):
        raise HTTPException(status_code=422,detail="invalid_event_languages")
    if currency is not None and currency not in CURRENCIES:
        raise HTTPException(status_code=422,detail="invalid_currency")

def poster_setup(db, main, request, event, data_url: str):
    ctype,blob=main.decode_demo_poster(data_url)
    item=db.query(main.DemoEventPoster).filter(main.DemoEventPoster.event_id==event.id).first()
    if item is None:
        item=main.DemoEventPoster(event_id=event.id,content_type=ctype,image_bytes=blob)
        db.add(item)
    else:
        item.content_type=ctype
        item.image_bytes=blob
    # Same-origin public gateway. Do not expose the internal Railway API host.
    # A stable URL leaves already-mounted <img> elements showing old bytes.
    # Version by content so every replacement is requested immediately.
    version=hashlib.sha256(blob).hexdigest()[:20]
    event.image_url=f"/api/gateway/demo/events/{event.id}/poster?v={version}"

def install_demo_roles(app, get_db, main):
    def current(
        authorization: str | None = Header(default=None),
        db: Session = Depends(get_db),
    ) -> WebAccount:
        return account_lookup(db,authorization)

    def managing(
        account: WebAccount = Depends(current),
        db: Session = Depends(get_db),
    ) -> WebAccount:
        ensure_manage(db,account)
        return account

    @app.get("/demo/manage/me")
    def whoami(account: WebAccount=Depends(current),db: Session=Depends(get_db)):
        from demo_organizer_teams import member_owners
        team_owners = sorted(member_owners(db, account.id))
        actual_role = role_for(db, account)
        return {
            "account_id":account.id,"email":account.email,
            "role":"organizer" if actual_role == "participant" and team_owners else actual_role,
            "base_role": actual_role, "team_organization_ids": team_owners,
        }

    @app.get("/demo/manage/events")
    def my_events(account: WebAccount=Depends(managing),db: Session=Depends(get_db)):
        from demo_organizer_teams import manageable_owner_ids
        q=db.query(main.Event)
        if role_for(db,account) != "global_admin":
            q=q.join(EventOwnership,EventOwnership.event_id == main.Event.id).filter(
                EventOwnership.owner_account_id.in_(manageable_owner_ids(db, account.id)))
        events=q.order_by(main.Event.id.desc()).all()
        return [event_data(event,db,main) for event in events]

    @app.get("/demo/manage/events/{event_id}")
    def my_event(event_id: int,account: WebAccount=Depends(managing),db: Session=Depends(get_db)):
        ensure_owner(db,event_id,account)
        event=db.query(main.Event).filter(main.Event.id==event_id).first()
        if event is None:
            raise HTTPException(status_code=404,detail="event_not_found")
        return event_data(event,db,main)

    @app.post("/demo/manage/events",status_code=201)
    def new_event(
        payload: CreateManageEvent,request: Request,
        account: WebAccount=Depends(managing),db: Session=Depends(get_db),
    ):
        validate_payload(payload.languages,payload.currency)
        from demo_pilot_ops import EventPilotSettings, validate_reminders
        reminder_intervals = validate_reminders(payload.reminder_minutes)
        reminder_message = payload.reminder_text.strip()
        if not reminder_message:
            raise HTTPException(422, "reminder_message_required")
        if payload.starts_at is None:
            raise HTTPException(status_code=422,detail="date_required")
        from demo_organizer_teams import resolve_event_owner
        owning_account_id = resolve_event_owner(db, account, payload.organization_account_id)
        # Existing bot event-creation logic remains the source of truth.
        values=payload.model_dump(exclude={"poster_data_url","country_code","city","gallery_urls","video_url","venue_url","organizer_url","tags","reminder_minutes","visibility","organization_account_id"})
        validate_media_urls(payload.gallery_urls,payload.video_url)
        normalized_tags = normalize_tags(payload.tags, {k for k, c in catalog(db).items() if c["active"]})
        from main import EventCreate
        # Price is informational; neither booking nor publication requires
        # organizer payment instructions in registration-only mode.
        values["payment_instructions"]=""
        # The Telegram bot currently delivers one reminder, at the closest
        # configured offset. Email can deliver all configured offsets.
        values["reminder_minutes_before"]=min(reminder_intervals)
        values["reminder_text"]=reminder_message
        created=main.create_event_record(EventCreate(**values),db,commit=False)
        if not isinstance(created,dict) or "id" not in created:
            raise HTTPException(status_code=422,detail=created.get("error","create_failed") if isinstance(created,dict) else "create_failed")
        eid=created["id"]
        event=db.query(main.Event).filter(main.Event.id==eid).first()
        db.add(EventPilotSettings(event_id=eid,reminder_minutes_json=json.dumps(reminder_intervals)))
        db.add(EventOwnership(event_id=eid,owner_account_id=owning_account_id))
        set_publication(db,eid,"draft")
        from demo_event_access import set_visibility
        set_visibility(db,eid,payload.visibility)
        save_place(db, DemoEventPlace, "event_id", eid, payload.country_code, payload.city)
        if payload.poster_data_url:
            poster_setup(db,main,request,event,payload.poster_data_url)
        save_media(db,eid,payload.gallery_urls,payload.video_url)
        save_details(db,eid,payload.venue_url or "",normalized_tags,payload.organizer_url or "")
        audit(db,eid,account.id,"create")
        db.commit()
        db.refresh(event)
        return event_data(event,db,main)

    @app.delete("/demo/manage/events/{event_id}")
    def delete_unused_event(
        event_id: int, account: WebAccount=Depends(managing),
        db: Session=Depends(get_db),
    ):
        """Permanently remove an owned event ONLY when it has no activity.

        TICKETTREAT CRITICAL — OWNER REVIEW REQUIRED.
        Cancellation, publication and event dates are NOT evidence of guest
        activity: allow removal of old, future and cancelled test events, but
        never erase historical registrations, tickets, payments, reservations,
        notices delivered to users or marketing campaigns.
        Lock the Event row before checking those dependent records. All SQL
        mutations commit atomically; preserve the non-FK audit trail.
        """
        ensure_owner(db,event_id,account)
        # Destructive deletion is reserved for the actual event owner and the
        # global admins, even when a team member can edit/check in guests.
        owner = db.get(EventOwnership, event_id)
        if (owner is None or (owner.owner_account_id != account.id
                and role_for(db, account) != "global_admin")):
            raise HTTPException(403, "event_deletion_owner_only")
        event=(db.query(main.Event).filter(main.Event.id==event_id)
               .with_for_update().first())
        if event is None:
            raise HTTPException(status_code=404,detail="event_not_found")
        publication=db.get(EventPublication,event_id)
        is_unused_draft=bool(publication and publication.status=="draft"
                             and not event.is_cancelled)
        conflict="draft_has_activity_cannot_delete" if is_unused_draft else "event_has_history_cannot_delete"

        from demo_paid_reservations import PaidReservation
        from demo_waitlist_offers import WaitlistOffer
        from demo_legacy import LegacyTicketClaim
        from demo_email import EventNotice, EmailOutbox
        from demo_telegram_notifications import TelegramNotificationOutbox, TelegramReminderBatch
        from demo_broadcast import BroadcastCampaign
        from demo_event_chat import EventChatThread
        # No existing or historical registrations, QR passes, waiting/expired
        # applications, paid holds, notifications or campaigns can be erased.
        # Checking *every* status prevents dropping cancelled/expired evidence.
        protected=(
            main.Registration, main.DemoTicket, main.DemoWaitlist,
            main.RegistrationPayment, LegacyTicketClaim, PaidReservation,
            WaitlistOffer, TelegramNotificationOutbox,
            TelegramReminderBatch, BroadcastCampaign, EventChatThread,
        )
        for model in protected:
            event_column=model.__table__.c.event_id
            if db.query(event_column).filter(event_column==event_id).first() is not None:
                raise HTTPException(status_code=409,detail=conflict)

        # An event edit or cancellation can leave an EventNotice with zero
        # recipients. Only recipient-free notices are metadata; never erase
        # email delivery history (sent, failed or pending).
        notice_ids=[
            notice_id for (notice_id,) in db.query(EventNotice.id).filter(
                EventNotice.event_id==event_id).all()
        ]
        if notice_ids and db.query(EmailOutbox.id).filter(
            EmailOutbox.notice_id.in_(notice_ids)).first() is not None:
            raise HTTPException(status_code=409,detail=conflict)

        from demo_pilot_ops import EventPilotSettings, EventCheckinStaff
        from demo_event_access import EventAccess
        # Event metadata is safe to remove only once the activity checks pass.
        # Remove FK-bound metadata before deleting events.id; never cascade
        # from the event itself into participant data.
        gallery_keys=[
            key for (key,) in db.query(EventGalleryImage.object_key).filter(
                EventGalleryImage.event_id==event_id,
                EventGalleryImage.object_key.isnot(None)).all()
        ]
        for model in (
            EventGalleryImage, EventMedia, main.DemoEventPoster,
            main.EventLanguageSetting, main.EventPaymentSettings,
            DemoEventPlace, EventCheckinStaff, EventPilotSettings,
            EventNotice, EventAccess, EventPublication, EventOwnership,
        ):
            db.query(model).filter(model.__table__.c.event_id==event_id).delete(
                synchronize_session=False
            )
        # Retain a minimal event-ID audit trail (this table has no event FK).
        audit(db,event_id,account.id,"delete",
              "unused_event:"+("cancelled" if event.is_cancelled else
                               (publication.status if publication else "legacy")) )
        db.delete(event)
        db.commit()

        # Private object storage cleanup is best effort, after SQL commit.
        # Existing remove() already logs storage failures without exposing keys.
        if gallery_keys:
            from demo_media_store import remove
            for key in gallery_keys:
                remove(key)
        return {"status":"deleted","event_id":event_id}

    @app.put("/demo/manage/events/{event_id}/visibility")
    def change_visibility(event_id: int, payload: EventVisibilityUpdate,
                          account: WebAccount=Depends(managing),
                          db: Session=Depends(get_db)):
        ensure_owner(db,event_id,account)
        event=db.get(main.Event,event_id)
        if event is None:
            raise HTTPException(404,"event_not_found")
        from demo_event_access import set_visibility, is_unlisted
        previous="link_only" if is_unlisted(db,event_id) else "public"
        from demo_event_alerts import track_event
        track_event(db,event_id,already_public=previous=="public" and publication_state(db,event_id)["visible"])
        set_visibility(db,event_id,payload.visibility)
        audit(db,event_id,account.id,"visibility",f"{previous}->{payload.visibility}")
        db.commit()
        return event_data(event,db,main)

    @app.put("/demo/manage/events/{event_id}/publication")
    def change_publication(event_id:int,payload:PublicationUpdate,
                           account:WebAccount=Depends(managing),
                           db:Session=Depends(get_db)):
        ensure_owner(db,event_id,account)
        event=db.query(main.Event).filter(
            main.Event.id==event_id
        ).with_for_update().first()
        if event is None:
            raise HTTPException(404,"event_not_found")
        if event.is_cancelled:
            raise HTTPException(409,"event_is_cancelled")
        if payload.status=="draft":
            # Hiding events with issued passes or waiting attendees breaks
            # existing users' links. Cancellation is a separate audited flow.
            has_tickets=db.query(main.DemoTicket.id).filter(
                main.DemoTicket.event_id==event_id,
                main.DemoTicket.ticket_status=="active",
            ).first()
            from demo_paid_reservations import PaidReservation
            has_paid=db.query(PaidReservation.id).filter(
                PaidReservation.event_id==event_id,
                PaidReservation.status=="pending",
                PaidReservation.expires_at>datetime.now(timezone.utc),
            ).first()
            has_waiters=db.query(main.DemoWaitlist.id).filter(
                main.DemoWaitlist.event_id==event_id,
                main.DemoWaitlist.status=="waiting",
            ).first()
            if has_tickets or has_waiters or has_paid or main.get_registered_count(db,event_id)>0:
                raise HTTPException(409,"cannot_unpublish_with_attendees")
        else:
            if not event.title or not event.title.strip() or not event.description or not event.description.strip():
                raise HTTPException(422,"publish_requires_title_and_description")
            if not event.location or not event.location.strip():
                raise HTTPException(422,"publish_requires_venue")
            place=db.query(DemoEventPlace).filter(DemoEventPlace.event_id==event_id).first()
            if not place or not place.country_code:
                raise HTTPException(422,"publish_requires_country")
            if not event.starts_at or main.event_is_past(event):
                raise HTTPException(422,"publish_requires_future_start")
            if not event.max_participants or event.max_participants<1:
                raise HTTPException(422,"publish_requires_capacity")
            if not main.get_event_languages(db,event_id):
                raise HTTPException(422,"publish_requires_languages")
            if payload.status=="scheduled":
                if payload.publish_at is None or payload.publish_at.tzinfo is None:
                    raise HTTPException(422,"publish_at_timezone_required")
                now=datetime.now(timezone.utc)
                from demo_publication import utc
                publish_at=utc(payload.publish_at)
                event_start=main.normalize_event_datetime(event.starts_at).astimezone(timezone.utc)
                if not now < publish_at < event_start:
                    raise HTTPException(422,"publish_at_must_precede_event")
            elif payload.publish_at is not None:
                raise HTTPException(422,"publish_at_only_for_scheduled")
        from demo_event_access import is_unlisted
        from demo_event_alerts import track_event
        track_event(db,event_id,already_public=publication_state(db,event_id)["visible"] and not is_unlisted(db,event_id))
        set_publication(db,event_id,payload.status,payload.publish_at)
        audit(db,event_id,account.id,"publication",payload.status)
        db.commit()
        db.refresh(event)
        return event_data(event,db,main)

    @app.post("/demo/manage/events/{event_id}/duplicate",status_code=201)
    def duplicate_event(event_id:int,payload:EventDuplicateOptions,request:Request,
                        account:WebAccount=Depends(managing),
                        db:Session=Depends(get_db)):
        ensure_owner(db,event_id,account)
        source=db.query(main.Event).filter(main.Event.id==event_id).first()
        if source is None:
            raise HTTPException(404,"event_not_found")
        place=db.query(DemoEventPlace).filter(DemoEventPlace.event_id==event_id).first()
        if place is None or not place.country_code:
            raise HTTPException(422,"set_source_country_first")
        original=db.query(EventMedia).filter(EventMedia.event_id==event_id).first()
        external=json.loads(original.gallery_json or "[]") if original else []
        video=original.video_url if original else None
        source_details=details_dict(db,event_id)
        source_poster=db.query(main.DemoEventPoster).filter(
            main.DemoEventPoster.event_id==event_id,
        ).first()
        poster=None
        if source_poster is not None:
            poster="data:"+source_poster.content_type+";base64,"+base64.b64encode(
                source_poster.image_bytes).decode("ascii")
        languages=main.get_event_languages(db,event_id)
        if not languages:
            raise HTTPException(422,"source_languages_missing")
        data=CreateManageEvent(
            title=(source.title[:240]+" (копия)") if len(source.title)<241 else source.title[:255],
            organizer=source.organizer,location=source.location,
            description=source.description,max_participants=source.max_participants,
            price=source.price or Decimal("0"),currency=source.currency or "CZK",
            starts_at=payload.starts_at or source.starts_at,
            visibility="link_only" if __import__("demo_event_access").is_unlisted(db,event_id) else "public",
            languages=languages,country_code=place.country_code,city=place.city,
            gallery_urls=external,video_url=video,poster_data_url=poster,
            venue_url=source_details["venue_url"],organizer_url=source_details["organizer_url"],tags=[key for key, cat in catalog(db).items() if cat["active"] and key in source_details["tags"]],
            reminder_minutes=__import__("demo_pilot_ops").effective_settings(db, source.id)["reminder_minutes"],
            reminder_text=(source.reminder_text or "Your TicketTreat event starts soon."),
            payment_instructions="",
        )
        # Copy only editorial media; fail before creating the new event if limits have changed.
        source_images=db.query(EventGalleryImage).filter(
            EventGalleryImage.event_id==event_id,
        ).order_by(EventGalleryImage.id).all()
        if len(source_images)+len(external)>8:
            raise HTTPException(409,"gallery_limit_reached")
        result=new_event(data,request,account,db)
        for image in source_images:
            db.add(EventGalleryImage(event_id=result["id"],
                                     content_type=image.content_type,
                                     image_bytes=image.image_bytes))
        audit(db,result["id"],account.id,"duplicate",f"from:{event_id}")
        db.commit()
        return event_data(db.get(main.Event,result["id"]),db,main)

    def lock_editable_event(db, event_id):
        event = db.query(main.Event).filter(main.Event.id == event_id).with_for_update().first()
        if event is None:
            raise HTTPException(404, "event_not_found")
        if event.is_cancelled:
            raise HTTPException(409, "event_is_cancelled")
        return event

    @app.patch("/demo/manage/events/{event_id}")
    def modify_event(
        event_id: int,payload: UpdateManageEvent,request:Request,
        account:WebAccount=Depends(managing),db:Session=Depends(get_db),
    ):
        ensure_owner(db,event_id,account)
        event=lock_editable_event(db, event_id)
        values=payload.model_dump(exclude_unset=True)
        poster=values.pop("poster_data_url",None)
        gallery=values.pop("gallery_urls",None)
        video=values.pop("video_url",None)
        venue=values.pop("venue_url",None)
        organizer_url=values.pop("organizer_url",None)
        # Never retain a link to a previous named host unless explicitly supplied again.
        if organizer_url is None and "organizer" in values and values["organizer"] != event.organizer:
            organizer_url=""
        tags=values.pop("tags",None)
        geo_country=values.pop("country_code",None)
        geo_city=values.pop("city",None)
        if not values and poster is None and gallery is None and video is None and venue is None and organizer_url is None and tags is None and geo_country is None and geo_city is None:
            raise HTTPException(status_code=422,detail="no_changes")
        validate_payload(values.get("languages"),values.get("currency"))
        if "reminder_text" in values:
            values["reminder_text"] = (values["reminder_text"] or "").strip() or "Your TicketTreat event starts soon."
        cap=values.get("max_participants",event.max_participants)
        if cap is not None and cap < main.get_registered_count(db,event_id):
            raise HTTPException(status_code=409,detail="capacity_below_registration_count")
        if "starts_at" in values and values["starts_at"] is None:
            raise HTTPException(status_code=422,detail="date_required")
        if "price" in values and values["price"] is None:
            raise HTTPException(status_code=422,detail="invalid_price")
        validate_media_urls(gallery, video)
        if tags is not None:
            allowed = {k for k, c in catalog(db).items() if c["active"]}
            tags = normalize_tags(tags, allowed.union(details_dict(db, event_id)["tags"]))
        if gallery is not None:
            uploaded = db.query(EventGalleryImage).filter(
                EventGalleryImage.event_id == event_id
            ).count()
            if len(gallery)+uploaded > 8:
                raise HTTPException(409,"gallery_limit_reached")
        if poster:
            main.decode_demo_poster(poster)  # fail before updating event
        original_start=event.starts_at
        original_location=event.location
        if values:
            from main import EventUpdate
            outcome=main.update_event(event_id,EventUpdate(**values),db=db,commit=False)
            if isinstance(outcome,dict) and outcome.get("error"):
                raise HTTPException(status_code=422,detail=outcome["error"])
        if geo_country is not None or geo_city is not None:
            previous=db.query(DemoEventPlace).filter(DemoEventPlace.event_id==event_id).first()
            country=geo_country if geo_country is not None else (previous.country_code if previous else None)
            city=geo_city if geo_city is not None else (previous.city if previous else None)
            save_place(db, DemoEventPlace, "event_id", event_id, country, city)
        if poster:
            poster_setup(db,main,request,event,poster)
        save_media(db,event_id,gallery,video)
        save_details(db,event_id,venue,tags,organizer_url)
        # Transactional service messages for material changes only.
        changes=[]
        if event.starts_at != original_start:
            from demo_email import event_date
            changes.append("Previous date/time: "+event_date(original_start)
                           +"; New date/time: "+event_date(event.starts_at))
            # Suppress obsolete reminders for the old start time and
            # enqueue fresh reminders only for verified active holders.
            from demo_email import EmailOutbox, queue_event_reminder, ticket_language
            db.query(EmailOutbox).filter(
                EmailOutbox.kind=="reminder",
                EmailOutbox.state=="pending",
                EmailOutbox.ticket_id.in_(
                    db.query(main.DemoTicket.id).filter(
                        main.DemoTicket.event_id==event_id
                    )
                ),
            ).update({EmailOutbox.state:"skipped"},synchronize_session=False)
            for ticket in db.query(main.DemoTicket).filter(
                main.DemoTicket.event_id==event_id,
                main.DemoTicket.ticket_status=="active",
            ).all():
                guest=db.get(main.DemoGuest,ticket.guest_id)
                if guest is not None:
                    queue_event_reminder(db,event=event,guest=guest,ticket=ticket,
                                         language=ticket_language(db,ticket.id))
        if event.location != original_location:
            changes.append("Previous location: "+str(original_location or "Not specified")
                           +"; New location: "+str(event.location or "Not specified"))
        if changes:
            from demo_email import queue_event_notice
            queue_event_notice(db,event=event,kind="change",message="; ".join(changes))
        audit(db,event_id,account.id,"edit",",".join(values.keys())+(",poster" if poster else "")+(",geography" if geo_country is not None or geo_city is not None else "")+(",details" if venue is not None or organizer_url is not None or tags is not None else ""))
        db.commit()
        db.refresh(event)
        return event_data(event,db,main)

    @app.post("/demo/manage/events/{event_id}/cancel")
    def cancel_event(
        event_id:int,payload:CancelManageEvent,
        account:WebAccount=Depends(managing),db:Session=Depends(get_db),
    ):
        ensure_owner(db,event_id,account)
        # Serialize against checkout, event edits, and concurrent cancellation.
        # Snapshot active recipients before invalidating tickets, in one transaction.
        event=db.query(main.Event).filter(main.Event.id==event_id).with_for_update().first()
        if event is None:
            raise HTTPException(status_code=404,detail="event_not_found")
        if event.is_cancelled:
            raise HTTPException(status_code=409,detail="already_cancelled")
        reason=payload.reason.strip()
        if len(reason)<8:
            raise HTTPException(status_code=422,detail="cancellation_reason_required")
        event.is_cancelled=True
        event.cancellation_reason=reason
        event.cancelled_at=datetime.now(timezone.utc).replace(tzinfo=None)
        # The notice is queued BEFORE entries become invalid; no unverified
        # addresses are contacted. Delivery awaits a configured mail provider.
        from demo_email import queue_event_notice
        queue_event_notice(db,event=event,kind="cancel",message=reason)
        for ticket in db.query(main.DemoTicket).filter(
            main.DemoTicket.event_id==event_id,
            main.DemoTicket.ticket_status=="active",
        ).all():
            ticket.ticket_status="cancelled"
            ticket.payment_status=("not_required" if ticket.payment_provider in {"free","legacy_free"}
                                   else "cancelled_demo")
            ticket.cancelled_at=event.cancelled_at
        audit(db,event_id,account.id,"cancel",reason)
        db.commit()
        db.refresh(event)
        return event_data(event,db,main)

    @app.get("/demo/events/{event_id}/gallery/{image_id}")
    def public_gallery_image(event_id:int,image_id:int,db:Session=Depends(get_db),
                             authorization:str|None=Header(default=None),
                             invite:str|None=None):
        if publication_state(db,event_id)["visible"]:
            from demo_event_access import require_media_access
            require_media_access(db,event_id,invite,authorization)
        else:
            ensure_owner(db,event_id,account_lookup(db,authorization))
        image=db.query(EventGalleryImage).filter(
            EventGalleryImage.id==image_id,
            EventGalleryImage.event_id==event_id,
        ).first()
        if image is None:
            raise HTTPException(404,"gallery_image_not_found")
        if image.object_key:
            from demo_media_store import load
            content=load(image.object_key)
        else:
            content=image.image_bytes
        return Response(content=content,media_type=image.content_type,
                        headers={"Cache-Control":"private, no-store" if __import__("demo_event_access").is_unlisted(db,event_id) else "public, max-age=3600",
                                 "X-Content-Type-Options":"nosniff"})

    @app.delete("/demo/manage/events/{event_id}/poster")
    def delete_poster(event_id:int, account:WebAccount=Depends(managing), db:Session=Depends(get_db)):
        ensure_owner(db, event_id, account)
        event = lock_editable_event(db, event_id)
        db.query(main.DemoEventPoster).filter(main.DemoEventPoster.event_id == event_id).delete()
        event.image_url = None
        event.telegram_photo_file_id = None
        audit(db, event_id, account.id, "poster_delete")
        db.commit()
        return {"status": "deleted"}

    @app.post("/demo/manage/events/{event_id}/gallery/remove-link")
    def remove_gallery_link(event_id:int, payload:GalleryLinkRemoval,
                            account:WebAccount=Depends(managing), db:Session=Depends(get_db)):
        ensure_owner(db, event_id, account)
        lock_editable_event(db, event_id)
        media = db.get(EventMedia, event_id)
        urls = json.loads(media.gallery_json or "[]") if media else []
        if payload.url not in urls:
            raise HTTPException(404, "gallery_image_not_found")
        urls.remove(payload.url)
        media.gallery_json = json.dumps(urls, ensure_ascii=False)
        audit(db, event_id, account.id, "gallery_delete", "linked photo")
        db.commit()
        return {"status": "deleted"}

    @app.post("/demo/manage/events/{event_id}/gallery",status_code=201)
    def upload_gallery(event_id:int,payload:GalleryUpload,
                       account:WebAccount=Depends(managing),db:Session=Depends(get_db)):
        ensure_owner(db,event_id,account)
        lock_editable_event(db, event_id)
        media=db.get(EventMedia,event_id)
        urls=json.loads(media.gallery_json or "[]") if media else []
        uploaded=db.query(EventGalleryImage).filter(EventGalleryImage.event_id==event_id).count()
        if len(urls)+uploaded>=8:raise HTTPException(409,"gallery_limit_reached")
        content_type,blob=main.decode_demo_poster(payload.data_url)
        if len(blob)>2*1024*1024:raise HTTPException(413,"gallery_image_too_large")
        from demo_media_store import configured,store
        object_key=None
        if configured():
            object_key,content_type=store(event_id,blob)
            blob=None
        image=EventGalleryImage(event_id=event_id,content_type=content_type,image_bytes=blob,
                                object_key=object_key,position=uploaded,is_cover=(uploaded==0))
        db.add(image)
        db.flush()
        audit(db,event_id,account.id,"gallery_upload",f"image:{image.id}")
        db.commit()
        return {"id":image.id,"url":f"/api/gateway/demo/events/{event_id}/gallery/{image.id}"}

    @app.delete("/demo/manage/events/{event_id}/gallery/{image_id}")
    def delete_gallery(event_id:int,image_id:int,account:WebAccount=Depends(managing),
                       db:Session=Depends(get_db)):
        ensure_owner(db,event_id,account)
        lock_editable_event(db, event_id)
        image=db.query(EventGalleryImage).filter(
            EventGalleryImage.id==image_id,EventGalleryImage.event_id==event_id
        ).first()
        if image is None:raise HTTPException(404,"gallery_image_not_found")
        key=image.object_key
        others = db.query(EventGalleryImage).filter(
            EventGalleryImage.event_id == event_id, EventGalleryImage.id != image_id
        ).order_by(EventGalleryImage.position, EventGalleryImage.id).all()
        for position, other in enumerate(others):
            other.position = position
            if image.is_cover:
                other.is_cover = position == 0
        db.delete(image)
        audit(db,event_id,account.id,"gallery_delete",f"image:{image_id}")
        db.commit()
        if key:
            from demo_media_store import remove
            remove(key)
        return {"status":"deleted","id":image_id}

    @app.put("/demo/manage/events/{event_id}/gallery/order")
    def gallery_order(event_id:int,payload:GallerySort,
                      account:WebAccount=Depends(managing),db:Session=Depends(get_db)):
        ensure_owner(db,event_id,account)
        lock_editable_event(db, event_id)
        images=db.query(EventGalleryImage).filter(EventGalleryImage.event_id==event_id).all()
        actual={image.id for image in images}
        if len(set(payload.ordered_ids))!=len(payload.ordered_ids) or set(payload.ordered_ids)!=actual:
            raise HTTPException(422,"gallery_order_mismatch")
        if payload.cover_id is not None and payload.cover_id not in actual:
            raise HTTPException(422,"gallery_cover_not_in_event")
        selected=payload.cover_id if payload.cover_id is not None else payload.ordered_ids[0]
        ordered={id:i for i,id in enumerate(payload.ordered_ids)}
        for image in images:
            image.position=ordered[image.id]
            image.is_cover=image.id==selected
        audit(db,event_id,account.id,"gallery_sort",str(payload.ordered_ids))
        db.commit()
        return {"ordered_ids":payload.ordered_ids,"cover_id":selected}

    @app.get("/demo/manage/events/{event_id}/email-status")
    def email_status(event_id:int,account:WebAccount=Depends(managing),
                     db:Session=Depends(get_db)):
        ensure_owner(db,event_id,account)
        from demo_accounts import WebAccount
        from demo_account_recovery import VerifiedEmail
        from demo_email import EmailOutbox, configured
        verified=db.query(func.count(func.distinct(WebAccount.id))).select_from(
            main.DemoTicket
        ).join(WebAccount,WebAccount.guest_id==main.DemoTicket.guest_id).join(
            VerifiedEmail,VerifiedEmail.account_id==WebAccount.id
        ).filter(main.DemoTicket.event_id==event_id,
                 main.DemoTicket.ticket_status=="active").scalar() or 0
        states=db.query(EmailOutbox.state,func.count(EmailOutbox.id)).join(
            main.DemoTicket,main.DemoTicket.id==EmailOutbox.ticket_id
        ).filter(main.DemoTicket.event_id==event_id).group_by(EmailOutbox.state).all()
        from demo_telegram_notifications import (
            TelegramNotificationOutbox, configured as telegram_configured, recipient_ids,
        )
        # Owner-scoped aggregate telemetry; no Telegram IDs exposed.
        telegram_users = len(recipient_ids(db,event_id,main)) if telegram_configured() else 0
        telegram_states = db.query(
            TelegramNotificationOutbox.state,func.count(TelegramNotificationOutbox.id)
        ).filter(
            TelegramNotificationOutbox.event_id == event_id
        ).group_by(TelegramNotificationOutbox.state).all()
        return {"email_enabled":configured(),"verified_ticket_holders":verified,
                "message_states":{state:count for state,count in states},
                "telegram_enabled":telegram_configured(),
                "telegram_recipients":telegram_users,
                "telegram_message_states":{state:count for state,count in telegram_states},
                "scope":"operational event notifications only; marketing requires consent"}

    @app.get("/demo/manage/events/{event_id}/participants")
    def event_participants(event_id:int,account:WebAccount=Depends(managing),db:Session=Depends(get_db)):
        ensure_owner(db,event_id,account)
        # Existing ticket serialization preserved and scoped.
        result=main.demo_admin_event_tickets(event_id,_admin_key="",db=db)
        return {
            **result,
            "tickets":[redact_organizer_ticket(t) for t in result["tickets"]],
            "waitlist":[{
                **w,
                "guest":{k:v for k,v in w.get("guest",{}).items()
                         if k!="access_token"},
            } for w in result["waitlist"]],
        }

    @app.post("/demo/manage/events/{event_id}/participants/{ticket_id}/remove")
    def remove_event_participant(
        event_id:int,ticket_id:int,payload:RemoveParticipantRequest,
        account:WebAccount=Depends(managing),db:Session=Depends(get_db),
    ):
        """Organizer removes an unscanned ticket, retaining history and seats.

        Lock order is Event -> Ticket, matching checkout and cancellation.
        A completed check-in must not be erased; nor does this process money.
        """
        ensure_owner(db,event_id,account)
        reason=payload.reason.strip()
        if len(reason)<8:
            raise HTTPException(status_code=422,detail="participant_removal_reason_required")
        event=(db.query(main.Event).filter(main.Event.id==event_id)
               .with_for_update().first())
        if event is None:
            raise HTTPException(status_code=404,detail="event_not_found")
        if event.is_cancelled:
            raise HTTPException(status_code=409,detail="event_cancelled")
        ticket=(db.query(main.DemoTicket)
                .filter(main.DemoTicket.id==ticket_id,
                        main.DemoTicket.event_id==event_id)
                .with_for_update().first())
        if ticket is None:
            raise HTTPException(status_code=404,detail="ticket_not_found")
        if ticket.ticket_status!="active":
            raise HTTPException(status_code=409,detail="ticket_not_active")
        if ticket.checked_in_at is not None:
            raise HTTPException(status_code=409,detail="checked_in_ticket_cannot_be_removed")
        # With no TicketTreat payment processing, organizers can release an
        # unscanned place regardless of the ticket's recorded payment provider.
        # Never claim a refund: preserve paid/external payment state for audit.
        provider = ticket.payment_provider
        external_payment = provider not in {"free","legacy_free","registration_only","demo"}
        payment_followup_required = external_payment and ticket.payment_status not in {
            "not_required", "not_collected", "refunded"
        }
        ticket.ticket_status="cancelled"
        if not external_payment:
            ticket.payment_status=(
                "not_required" if provider in {"free","legacy_free"}
                else "not_collected" if provider=="registration_only"
                else "cancelled_demo"
            )
        ticket.cancelled_at=datetime.now(timezone.utc)
        db.flush()
        promoted=main.promote_demo_waitlist(db,event_id)
        if promoted is not None:
            db.flush()
            promoted_guest=db.get(main.DemoGuest,promoted.guest_id)
            from demo_email import queue_email
            queue_email(db,kind="ticket",
                event_key=f"ticket:{promoted.id}:issue:{hashlib.sha256(promoted.qr_token.encode()).hexdigest()[:20]}",
                recipient=promoted_guest.email if promoted_guest else None,
                guest_id=promoted.guest_id,ticket_id=promoted.id)
        # Only independently verified email/Telegram identities may receive
        # an individualized operational notification. No raw guest email proof.
        from demo_email import queue_email,ticket_language
        from demo_account_recovery import email_is_verified
        from demo_telegram_notifications import queue_ticket_removed
        guest=db.get(main.DemoGuest,ticket.guest_id)
        owner=db.query(WebAccount).filter(WebAccount.guest_id==ticket.guest_id).first()
        if owner is not None and owner.email and email_is_verified(db,owner.id):
            queue_email(db,kind="ticket_removed",
                event_key=f"ticket_removed:{ticket.id}:{int(ticket.cancelled_at.timestamp()*1000000)}",
                recipient=owner.email,guest_id=ticket.guest_id,
                ticket_id=ticket.id,language=ticket_language(db,ticket.id))
        queue_ticket_removed(db,event,ticket,main)
        audit(db,event_id,account.id,"remove_guest",
              f"ticket:{ticket.id};guest:{ticket.guest_id};"
              f"payment_provider:{ticket.payment_provider};"
              f"payment_refund_handling:{'external' if external_payment else 'not_applicable'};"
              f"reason:{reason}")
        db.commit()
        return {"status":"removed","ticket_id":ticket_id,"event_id":event_id,
                "promoted_ticket_id":promoted.id if promoted is not None else None,
                "manual_payment_followup_required":payment_followup_required}

    @app.post("/demo/manage/events/{event_id}/waitlist/{entry_id}/remove")
    def remove_event_waitlist_entry(
        event_id:int,entry_id:int,payload:RemoveParticipantRequest,
        account:WebAccount=Depends(managing),db:Session=Depends(get_db),
    ):
        """Withdraw an owned event's unclaimed waitlist entry or timed offer."""
        ensure_owner(db,event_id,account)
        reason=payload.reason.strip()
        if len(reason)<8:
            raise HTTPException(status_code=422,detail="participant_removal_reason_required")
        event=(db.query(main.Event).filter(main.Event.id==event_id)
               .with_for_update().first())
        if event is None:
            raise HTTPException(status_code=404,detail="event_not_found")
        entry=(db.query(main.DemoWaitlist)
               .filter(main.DemoWaitlist.id==entry_id,
                       main.DemoWaitlist.event_id==event_id)
               .with_for_update().first())
        if entry is None:
            raise HTTPException(status_code=404,detail="waitlist_entry_not_found")
        if entry.status not in {"waiting","offered"}:
            raise HTTPException(status_code=409,detail="waitlist_entry_not_active")
        active=db.query(main.DemoTicket.id).filter(
            main.DemoTicket.event_id==event_id,
            main.DemoTicket.guest_id==entry.guest_id,
            main.DemoTicket.ticket_status=="active").first()
        if active is not None:
            raise HTTPException(status_code=409,detail="participant_has_active_ticket")
        from demo_waitlist_offers import WaitlistOffer
        offer=(db.query(WaitlistOffer)
               .filter(WaitlistOffer.waitlist_id==entry.id)
               .with_for_update().first())
        if offer is not None and offer.status=="offered":
            offer.status="revoked"
        entry.status="cancelled"
        db.flush()
        promoted=main.promote_demo_waitlist(db,event_id)
        if promoted is not None:
            db.flush()
            promoted_guest=db.get(main.DemoGuest,promoted.guest_id)
            from demo_email import queue_email
            queue_email(db,kind="ticket",
                event_key=f"ticket:{promoted.id}:issue:{hashlib.sha256(promoted.qr_token.encode()).hexdigest()[:20]}",
                recipient=promoted_guest.email if promoted_guest else None,
                guest_id=promoted.guest_id,ticket_id=promoted.id)
        audit(db,event_id,account.id,"remove_waiting",
              f"entry:{entry.id};guest:{entry.guest_id};reason:{reason}")
        db.commit()
        return {"status":"removed","waitlist_id":entry_id,"event_id":event_id,
                "promoted_ticket_id":promoted.id if promoted is not None else None}

    @app.get("/demo/manage/events/{event_id}/participants.csv")
    def participant_export(event_id:int,account:WebAccount=Depends(managing),db:Session=Depends(get_db)):
        ensure_owner(db,event_id,account)
        route=next((r for r in app.routes if getattr(r,"path","")=="/demo/admin/events/{event_id}/participants.csv"),None)
        if route is None:
            raise HTTPException(status_code=500,detail="csv_export_not_available")
        # Directly delegate ONLY after server-side ownership authorization.
        return route.endpoint(event_id=event_id,_admin_key="",db=db)

    def _secure_checkin(qr_token: str, account: WebAccount, db: Session,
                        expected_event_id: int | None = None):
        ticket=(db.query(main.DemoTicket).filter(main.DemoTicket.qr_token==qr_token)
                .with_for_update().first())
        if ticket is None:
            raise HTTPException(status_code=404,detail="ticket_not_found")
        ensure_owner(db,ticket.event_id,account)
        if expected_event_id is not None and ticket.event_id != expected_event_id:
            raise HTTPException(status_code=409,detail="wrong_event_ticket")
        # A QR token is a single-use admission credential. Do not report
        # success for a replay; preserve the existing read-only ticket state.
        if ticket.ticket_status != "active":
            raise HTTPException(status_code=409,detail="ticket_not_active")
        from demo_account_bans import require_guest_active
        require_guest_active(db, ticket.guest_id)
        event=db.get(main.Event,ticket.event_id)
        if event is None or event.is_cancelled:
            raise HTTPException(status_code=409,detail="event_cancelled")
        if ticket.checked_in_at is not None:
            return {"status":"already_checked_in",
                    "ticket":redact_organizer_ticket(main.demo_ticket_to_dict(ticket,db))}
        result=main.demo_admin_check_in(qr_token,_admin_key="",db=db)
        if result.get("status")=="checked_in":
            audit(db,ticket.event_id,account.id,"checkin",f"ticket:{ticket.id}")
            db.commit()
        return {**result,"ticket":redact_organizer_ticket(result["ticket"])}

    @app.post("/demo/manage/check-in")
    def secure_check_in(payload: ScanTicketPayload,account:WebAccount=Depends(managing),
                        db:Session=Depends(get_db)):
        # QR proof is in the POST body so edge/router access logs do not
        # persist ticket bearer credentials as part of the URL.
        return _secure_checkin(payload.qr_token,account,db,payload.event_id)

    @app.post("/demo/manage/check-in/{qr_token}")
    def check_in(qr_token:str,account:WebAccount=Depends(managing),
                 db:Session=Depends(get_db)):
        # Existing link shape remains available in development only.
        if security_enabled():
            raise HTTPException(status_code=410,detail="use_body_based_checkin")
        return _secure_checkin(qr_token,account,db)

    @app.get("/demo/manage/organizers")
    def list_organizers(account:WebAccount=Depends(managing),db:Session=Depends(get_db)):
        if role_for(db,account)!="global_admin":
            raise HTTPException(status_code=403,detail="global_admin_only")
        rows=db.query(WebAccount,WebAccountRole).join(
            WebAccountRole,WebAccountRole.account_id==WebAccount.id
        ).filter(WebAccountRole.role=="organizer").order_by(WebAccount.id).all()
        return [{"account_id":a.id,"name":f"{a.first_name} {a.last_name}","email":a.email} for a,_ in rows]

    @app.put("/demo/manage/events/{event_id}/owner")
    def assign_owner(event_id:int,payload:AssignOwner,account:WebAccount=Depends(managing),db:Session=Depends(get_db)):
        if role_for(db,account)!="global_admin":
            raise HTTPException(status_code=403,detail="global_admin_only")
        event=db.query(main.Event).filter(main.Event.id==event_id).first()
        owner=db.query(WebAccount).filter(WebAccount.id==payload.owner_account_id).first()
        if event is None or owner is None:
            raise HTTPException(status_code=404,detail="event_or_organizer_not_found")
        if role_for(db,owner)!="organizer":
            raise HTTPException(status_code=422,detail="target_must_be_organizer")
        record=db.query(EventOwnership).filter(EventOwnership.event_id==event_id).first()
        if record is None:
            record=EventOwnership(event_id=event_id,owner_account_id=owner.id)
            db.add(record)
        else:
            record.owner_account_id=owner.id
        audit(db,event_id,account.id,"assign_owner",str(owner.id))
        db.commit()
        return event_data(event,db,main)

    @app.get("/demo/manage/events/{event_id}/audit")
    def audit_log(event_id:int,account:WebAccount=Depends(managing),db:Session=Depends(get_db)):
        if role_for(db,account)!="global_admin":
            raise HTTPException(status_code=403,detail="global_admin_only")
        records=db.query(EventModerationLog).filter(EventModerationLog.event_id==event_id).order_by(EventModerationLog.id.desc()).limit(100).all()
        return [{"action":r.action,"details":r.details,"actor_account_id":r.actor_account_id,"at":r.created_at} for r in records]

class AccountAdminAudit(Base):
    """Non-secret audit trail of privileged changes, retained for review."""
    __tablename__ = "demo_account_admin_audit"
    id = Column(Integer, primary_key=True)
    actor_account_id = Column(Integer, nullable=False, index=True)
    target_account_id = Column(Integer, nullable=False, index=True)
    action = Column(String(48), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))


class RemoveParticipantRequest(BaseModel):
    reason: str = Field(min_length=8, max_length=500)

class ScanTicketPayload(BaseModel):
    qr_token: str = Field(min_length=24,max_length=80)
    event_id: int | None = Field(default=None,gt=0)


class GlobalAdminGrantRequest(BaseModel):
    email: str = Field(min_length=5, max_length=255)


class AccountRoleChange(BaseModel):
    role: str = Field(pattern="^(participant|organizer)$")


class AccountBanRequest(BaseModel):
    reason: str = Field(min_length=8, max_length=500)


def install_account_moderation(app, get_db):
    @app.post("/demo/auth/admin-claim")
    def claim_global_admin(
        payload: GlobalAdminClaim,
        request: Request,
        authorization: str | None = Header(default=None),
        db: Session = Depends(get_db),
    ):
        """Recover privileges with a server-side email allowlist AND secret.

        Never grant admin purely based on self-declared, unverified signup email.
        """
        account = account_lookup(db, authorization)
        email = (account.email or "").strip().casefold()
        claim_ip = authenticated_client_ip(request)
        guard_rate(db, "admin_claim_ip", claim_ip, 15, 3600)
        guard_rate(db, "admin_claim_account", str(account.id), 6, 3600)
        record_rate(db, "admin_claim_ip", claim_ip, 3600)
        record_rate(db, "admin_claim_account", str(account.id), 3600)
        from demo_account_recovery import email_is_verified
        if not email_is_verified(db, account.id):
            raise HTTPException(status_code=403, detail="email_verification_required")
        allowed_emails = permanent_global_admin_emails()
        configured_secret = os.getenv("GLOBAL_ADMIN_RECOVERY_SECRET", "")
        if (
            email not in allowed_emails
            or len(configured_secret) < 32
            or not hmac.compare_digest(
                configured_secret.encode("utf-8"),
                payload.recovery_key.encode("utf-8"),
            )
        ):
            raise HTTPException(status_code=403, detail="admin_recovery_denied")

        grant = db.query(GlobalAdminBinding).filter(
            GlobalAdminBinding.email == email
        ).first()
        if grant is None:
            db.add(GlobalAdminBinding(email=email, account_id=account.id))
        else:
            grant.account_id = account.id
            grant.claimed_at = datetime.now(timezone.utc)
        db.add(AccountAdminAudit(actor_account_id=account.id,target_account_id=account.id,
                                 action="admin_recovery_claim"))
        db.commit()
        return {"role": "global_admin", "account_id": account.id}

    def admin_account(
        authorization: str | None = Header(default=None),
        db: Session = Depends(get_db),
    ) -> WebAccount:
        account=account_lookup(db,authorization)
        if role_for(db,account)!="global_admin":
            raise HTTPException(status_code=403,detail="global_admin_only")
        return account

    def security_moderation_admin(
        authorization: str | None = Header(default=None),
        db: Session = Depends(get_db),
    ) -> WebAccount:
        """Banning users is privileged and requires a current MFA challenge."""
        from demo_mfa import session_for, require_privileged_mfa
        account, session = session_for(db, authorization)
        if role_for(db, account) != "global_admin":
            raise HTTPException(403, "global_admin_only")
        require_privileged_mfa(db, account, session)
        return account


    install_categories(app, get_db, admin_account)

    @app.get("/demo/manage/global-admins")
    def list_global_admin_delegations(
        _admin: WebAccount = Depends(admin_account),
        db: Session = Depends(get_db),
    ):
        rows = db.query(GlobalAdminDelegation).filter(
            GlobalAdminDelegation.revoked_at.is_(None),
        ).order_by(GlobalAdminDelegation.granted_at.asc()).all()
        return [{"account_id":r.account_id,"email":r.email,"granted_at":r.granted_at}
                for r in rows]

    @app.post("/demo/manage/global-admins/grant")
    def grant_global_admin(
        payload: GlobalAdminGrantRequest,
        admin: WebAccount = Depends(admin_account),
        db: Session = Depends(get_db),
    ):
        """Grant only to an existing account with independently verified email."""
        from demo_accounts import normalize_email
        from demo_account_recovery import email_is_verified
        email = normalize_email(payload.email)
        target = db.query(WebAccount).filter(WebAccount.email == email).with_for_update().first()
        if target is None:
            raise HTTPException(404, "account_not_found_sign_up_first")
        if active_ban(db, target.id):
            raise HTTPException(409, "account_banned")
        if not email_is_verified(db, target.id):
            raise HTTPException(403, "target_email_verification_required")
        if target.id in global_admin_ids():
            return {"account_id":target.id,"email":email,"role":"global_admin"}
        # Never treat the address alone as an authorization secret.
        delegation = db.get(GlobalAdminDelegation,target.id)
        if delegation is None:
            delegation = GlobalAdminDelegation(account_id=target.id,email=email,
                                               granted_by=admin.id)
            db.add(delegation)
        else:
            delegation.email=email
            delegation.granted_by=admin.id
            delegation.granted_at=datetime.now(timezone.utc)
            delegation.revoked_at=None
        db.add(AccountAdminAudit(actor_account_id=admin.id,
                                  target_account_id=target.id,
                                  action="global_admin_granted"))
        db.commit()
        return {"account_id":target.id,"email":email,"role":"global_admin",
                "mfa_setup_required":True}

    @app.delete("/demo/manage/global-admins/{account_id}")
    def revoke_global_admin(
        account_id: int,
        admin: WebAccount = Depends(admin_account),
        db: Session = Depends(get_db),
    ):
        if account_id == admin.id or account_id in global_admin_ids():
            raise HTTPException(403, "protected_global_admin")
        delegation = db.query(GlobalAdminDelegation).filter(
            GlobalAdminDelegation.account_id == account_id
        ).with_for_update().first()
        if delegation is None or delegation.revoked_at is not None:
            raise HTTPException(404,"active_delegation_not_found")
        delegation.revoked_at=datetime.now(timezone.utc)
        db.add(AccountAdminAudit(actor_account_id=admin.id,
                                  target_account_id=account_id,
                                  action="global_admin_revoked"))
        db.commit()
        return {"status":"revoked","account_id":account_id}


    @app.post("/demo/auth/organizer-application",status_code=202)
    def request_organizer(payload: ApplicationDetails | None = None,
                          authorization:str|None=Header(default=None),
                          db:Session=Depends(get_db)):
        from demo_account_recovery import email_is_verified
        account=account_lookup(db,authorization)
        if role_for(db,account)!="participant":
            raise HTTPException(409,"already_privileged")
        if not email_is_verified(db,account.id):
            raise HTTPException(403,"email_verification_required")
        # Serialize first submissions and repeated requests for the same identity.
        db.query(WebAccount).filter(WebAccount.id==account.id).with_for_update().one()
        row=db.get(OrganizerApplication,account.id)
        submitted_at=datetime.now(timezone.utc)
        legacy=row is not None and row.details_json is None
        if row is not None and row.status not in {"rejected","needs_info"}:
            return {"status":row.status}
        if payload is None:
            raise HTTPException(422,"organizer_application_details_required")
        if row is not None and row.status=="rejected" and not legacy and (
                application_details(row) or {}).get("description")==payload.description:
            last=row.decided_at or row.created_at
            if last.tzinfo is None:
                last=last.replace(tzinfo=timezone.utc)
            if submitted_at-last < timedelta(hours=24):
                raise HTTPException(429,"organizer_application_retry_later")
        if row is None:
            row=OrganizerApplication(account_id=account.id,status="pending",created_at=submitted_at)
            db.add(row)
        else:
            row.status="pending";row.decided_at=None;row.decided_by=None
            row.created_at=submitted_at
        row.details_json=payload.model_dump_json()
        row.requested_fields_json=None
        row.application_updated_at=submitted_at
        row.decision_json=None
        row.pending_review_json=None
        db.flush()
        from demo_admin_telegram_alerts import enqueue_admin_alert
        enqueue_admin_alert(db,kind="admin_organizer",object_id=account.id,
                            notification_id=account.id,
                            occurrence=str(int(submitted_at.timestamp()*1000000)))
        queue_application_notice(db,row,account)
        db.add(AccountAdminAudit(actor_account_id=account.id,
            target_account_id=account.id,action="organizer_application_submitted"))
        db.commit()
        return {"status":"pending"}

    @app.get("/demo/auth/organizer-application")
    def organizer_status(authorization:str|None=Header(default=None),
                         db:Session=Depends(get_db)):
        account=account_lookup(db,authorization)
        row=db.get(OrganizerApplication,account.id)
        return {**application_state(row),"role":role_for(db,account)}

    @app.get("/demo/manage/organizer-applications")
    def pending_organizers(admin:WebAccount=Depends(admin_account),
                           db:Session=Depends(get_db)):
        results=db.query(OrganizerApplication,WebAccount).join(
            WebAccount,WebAccount.id==OrganizerApplication.account_id
        ).filter(OrganizerApplication.status.in_(["pending","needs_info"])).order_by(
            OrganizerApplication.created_at.asc()).limit(100).all()
        return [{"account_id":a.id,"email":a.email,"created_at":req.created_at,
                 **application_state(req)} for req,a in results]

    @app.post("/demo/manage/organizer-applications/{account_id}/request-information")
    def request_application_information(account_id:int,payload:InformationRequest,
                         admin:WebAccount=Depends(admin_account),db:Session=Depends(get_db)):
        application=db.query(OrganizerApplication).filter(
            OrganizerApplication.account_id==account_id).with_for_update().first()
        if application is None or application.details_json is None or application.status!="pending":
            raise HTTPException(409,"new_pending_application_required")
        target=db.get(WebAccount,account_id)
        if target is None or active_ban(db,account_id):
            raise HTTPException(409,"account_unavailable")
        application.status="needs_info"
        application.pending_review_json=None
        application.requested_fields_json=json.dumps(payload.fields)
        application.application_updated_at=datetime.now(timezone.utc)
        db.add(AccountAdminAudit(actor_account_id=admin.id,target_account_id=account_id,
                                action="organizer_information_requested"))
        queue_application_notice(db,application,target)
        db.commit()
        return {"status":"needs_info"}

    @app.post("/demo/manage/organizer-applications/{account_id}/decision")
    def decide_organizer(account_id:int,payload:OrganizerDecision,
                         admin:WebAccount=Depends(admin_account),
                         db:Session=Depends(get_db)):
        from demo_account_recovery import email_is_verified
        # Same lock order as resubmission; prevent stale role grants.
        target=db.query(WebAccount).filter(WebAccount.id==account_id).with_for_update().first()
        application=db.query(OrganizerApplication).filter(
            OrganizerApplication.account_id==account_id).with_for_update().first()
        if application is None or (application.status!="pending" and
                not (application.status=="needs_info" and not payload.approve)):
            raise HTTPException(404,"pending_application_not_found")
        if target is None or (payload.approve and not email_is_verified(db,target.id)):
            raise HTTPException(409,"account_or_verification_missing")
        if payload.approve and role_for(db,target)!="participant":
            raise HTTPException(409,"account_role_changed")
        if payload.approve and active_ban(db, account_id):
            raise HTTPException(409, "account_banned")
        if account_id==admin.id:
            raise HTTPException(403,"self_review_forbidden")
        if payload.revision!=revision(application):
            raise HTTPException(409,"organizer_application_changed")
        applicant_locale=(application_details(application) or {}).get("language")
        if applicant_locale and payload.language!=applicant_locale:
            raise HTTPException(422,"decision_language_mismatch")
        now=datetime.now(timezone.utc)
        snapshot=decision_snapshot(payload)
        application.status="approved" if payload.approve else "rejected"
        application.decided_at=now;application.decided_by=admin.id
        application.decision_json=json.dumps(snapshot,ensure_ascii=False)
        application.pending_review_json=None
        db.add(OrganizerApplicationReview(account_id=account_id,reviewer_id=admin.id,
            outcome=application.status,decision_json=application.decision_json,created_at=now))
        if payload.approve:
            role=db.get(WebAccountRole,target.id)
            if role is None:db.add(WebAccountRole(account_id=target.id,role="organizer"))
            else:role.role="organizer"
        db.add(AccountAdminAudit(actor_account_id=admin.id,
            target_account_id=account_id,action="organizer_approved" if payload.approve else "organizer_rejected"))
        application.application_updated_at=application.decided_at
        application.requested_fields_json=None
        queue_application_notice(db,application,target)
        db.commit()
        return {"status":application.status,"account_id":account_id}

    @app.get("/demo/manage/account-audit")
    def account_audit(
        _admin: WebAccount = Depends(admin_account),
        db: Session = Depends(get_db),
    ):
        records=db.query(AccountAdminAudit).order_by(AccountAdminAudit.id.desc()).limit(100).all()
        return [{"actor_account_id":r.actor_account_id,
                 "target_account_id":r.target_account_id,
                 "action":r.action,"created_at":r.created_at} for r in records]


    def merged_account_archives(db: Session) -> dict[int,int]:
        """The original Telegram-only principals remain as audit history.

        Only acknowledge a *completed* administrative merge if the immutable
        action names the source and target, and the source no longer owns
        credentials, sessions, event rights or tickets. This is not fuzzy
        matching by display names and never hides any unmerged account.
        """
        import re
        from demo_accounts import AuthIdentity, WebSession
        from demo_telegram import DemoTelegramIdentity
        # install_account_moderation does not receive the main module;
        # resolve this model only when a completed merge audit exists.
        from main import DemoTicket
        result:dict[int,int]={}
        audits=db.query(AccountAdminAudit).filter(
            AccountAdminAudit.action.like("manual_tg_shadow_%")
        ).all()
        for record in audits:
            match=re.fullmatch(r"manual_tg_shadow_(\d+)_to_(\d+)",record.action)
            if not match:
                continue
            source_id,target_id=map(int,match.groups())
            if (record.target_account_id!=target_id or source_id==target_id
                    or source_id in global_admin_ids()):
                continue
            source=db.get(WebAccount,source_id)
            target=db.get(WebAccount,target_id)
            if (source is None or target is None or source.email is not None
                    or source.password_hash!="!telegram-only"):
                continue
            old_role=db.get(WebAccountRole,source_id)
            if old_role is not None and old_role.role!="participant":
                continue
            if any((
                db.query(AuthIdentity.id).filter(AuthIdentity.account_id==source_id).first(),
                db.query(WebSession.id).filter(WebSession.account_id==source_id).first(),
                db.query(DemoTelegramIdentity.telegram_id).filter(
                    DemoTelegramIdentity.guest_id==source.guest_id).first(),
                db.query(DemoTicket.id).filter(
                    DemoTicket.guest_id==source.guest_id).first(),
                db.query(EventOwnership.event_id).filter(
                    EventOwnership.owner_account_id==source_id).first(),
                db.query(GlobalAdminDelegation.account_id).filter(
                    GlobalAdminDelegation.account_id==source_id,
                    GlobalAdminDelegation.revoked_at.is_(None)).first(),
            )):
                continue
            result[source_id]=target_id
        return result

    @app.get("/demo/manage/accounts")
    def accounts(
        include_merged: bool=False,
        _admin: WebAccount=Depends(admin_account),
        db: Session=Depends(get_db),
    ):
        from demo_organizer_teams import OrganizerTeamMember, INVITE_LIFETIME, utc, valid_owner
        from demo_organizer_profiles import OrganizerPublicProfile

        archives=merged_account_archives(db)
        rows=db.query(WebAccount).order_by(WebAccount.id.desc()).limit(300).all()
        bans=active_bans_for(db,[a.id for a in rows])
        visible=[a for a in rows if include_merged or a.id not in archives]
        visible_ids=[a.id for a in visible]
        roles={a.id: role_for(db,a) for a in visible}
        # Membership is independent of the account's primary role. Query it in
        # bulk for this privileged listing, never through a public endpoint.
        team_memberships={a.id: [] for a in visible}
        organizer_names={}
        if visible_ids:
            memberships=db.query(OrganizerTeamMember).filter(
                OrganizerTeamMember.member_account_id.in_(visible_ids),
                OrganizerTeamMember.status.in_(("active", "invited")),
            ).all()
            membership_owner_ids={row.owner_account_id for row in memberships}
            owner_ids=membership_owner_ids | {a.id for a in visible if roles[a.id]=="organizer"}
            if owner_ids:
                organizer_names={account_id: name for account_id,name in db.query(
                    OrganizerPublicProfile.account_id, OrganizerPublicProfile.display_name,
                ).filter(OrganizerPublicProfile.account_id.in_(owner_ids)).all()}
            eligible_owners={owner_id for owner_id in membership_owner_ids if valid_owner(db,owner_id)}
            now=datetime.now(timezone.utc)
            for member in memberships:
                if (member.owner_account_id not in eligible_owners
                        or member.member_account_id in archives
                        or (member.status=="invited" and
                            utc(member.invited_at)+INVITE_LIFETIME<=now)):
                    continue
                team_memberships[member.member_account_id].append({
                    "owner_account_id":member.owner_account_id,
                    "organization":organizer_names.get(member.owner_account_id)
                        or f"Organizer #{member.owner_account_id}",
                    "status":member.status,
                })
            for memberships_for_account in team_memberships.values():
                memberships_for_account.sort(key=lambda team:(team["status"]!="active",team["organization"].lower()))
        return [{
            "account_id":a.id,"email":a.email,
            "name":f"{a.first_name} {a.last_name}",
            "role":roles[a.id],
            "organizer_name":organizer_names.get(a.id) if roles[a.id]=="organizer" else None,
            "team_memberships":team_memberships[a.id],
            "merged_into_account_id":archives.get(a.id),
            "banned":a.id in bans,
            "permanent_ban":isinstance(bans.get(a.id),PermanentAccountBan),
            "ban_reason":bans[a.id].reason if a.id in bans else None,
            "banned_at":bans[a.id].created_at if a.id in bans else None,
        } for a in visible]

    @app.post("/demo/manage/accounts/{account_id}/ban")
    def ban_account(
        account_id: int, payload: AccountBanRequest,
        admin: WebAccount = Depends(security_moderation_admin), db: Session = Depends(get_db),
    ):
        reason=payload.reason.strip()
        if len(reason)<8:
            raise HTTPException(422,"ban_reason_required")
        target=(db.query(WebAccount).filter(WebAccount.id==account_id)
                .with_for_update().first())
        if target is None:
            raise HTTPException(404,"account_not_found")
        if target.id==admin.id or role_for(db,target)=="global_admin":
            raise HTTPException(403,"cannot_ban_global_admin")
        if target.id in merged_account_archives(db):
            raise HTTPException(409,"merged_account_locked")
        if active_ban(db,account_id):
            raise HTTPException(409,"account_already_banned")
        action=AccountBanAction(account_id=account_id,actor_account_id=admin.id,
                                action="ban",reason=reason)
        db.add(action)
        # A revoked browser session also makes its MFA elevation inert, but
        # deleting the residual proof and pending email claims is safer and
        # prevents an overlooked auth route from reusing an old factor.
        from demo_mfa import MFASession
        from demo_account_recovery import EmailChallenge, TelegramEmailClaim
        db.query(MFASession).filter(MFASession.account_id==account_id).delete(synchronize_session=False)
        db.query(EmailChallenge).filter(EmailChallenge.account_id==account_id).delete(synchronize_session=False)
        db.query(TelegramEmailClaim).filter(TelegramEmailClaim.account_id==account_id).delete(synchronize_session=False)
        db.query(WebSession).filter(WebSession.account_id==account_id).delete(synchronize_session=False)
        db.add(AccountAdminAudit(actor_account_id=admin.id,target_account_id=account_id,
                                 action="account_banned"))
        db.commit()
        return {"account_id":account_id,"banned":True,"ban_reason":reason,
                "banned_at":action.created_at}

    @app.delete("/demo/manage/accounts/{account_id}/ban")
    def unban_account(
        account_id: int, admin: WebAccount = Depends(security_moderation_admin),
        db: Session = Depends(get_db),
    ):
        target=(db.query(WebAccount).filter(WebAccount.id==account_id)
                .with_for_update().first())
        if target is None:
            raise HTTPException(404,"account_not_found")
        if permanent_ban(db,account_id) is not None:
            raise HTTPException(403,"account_permanently_banned")
        if not active_ban(db,account_id):
            raise HTTPException(409,"account_not_banned")
        db.add(AccountBanAction(account_id=account_id,actor_account_id=admin.id,
                                action="unban",reason="Administrator lifted the ban"))
        db.add(AccountAdminAudit(actor_account_id=admin.id,target_account_id=account_id,
                                 action="account_unbanned"))
        db.commit()
        # Sessions revoked on ban remain revoked after unban.
        return {"account_id":account_id,"banned":False}

    @app.get("/demo/manage/accounts/{account_id}/ban-history")
    def account_ban_history(
        account_id: int, _admin: WebAccount = Depends(security_moderation_admin),
        db: Session = Depends(get_db),
    ):
        if db.get(WebAccount,account_id) is None:
            raise HTTPException(404,"account_not_found")
        rows=(db.query(AccountBanAction).filter(AccountBanAction.account_id==account_id)
              .order_by(AccountBanAction.id.desc()).limit(100).all())
        history=[{"action":r.action,"reason":r.reason,"actor_account_id":r.actor_account_id,
                  "created_at":r.created_at} for r in rows]
        permanent=permanent_ban(db,account_id)
        if permanent is not None:
            history.insert(0,{"action":"permanent_ban","reason":permanent.reason,
                              "actor_account_id":0,"created_at":permanent.created_at})
        return history

    @app.put("/demo/manage/accounts/{account_id}/role")
    def change_role(
        account_id:int,payload:AccountRoleChange,
        _admin:WebAccount=Depends(admin_account),
        db:Session=Depends(get_db),
    ):
        target=db.query(WebAccount).filter(WebAccount.id==account_id).first()
        if target is None:
            raise HTTPException(status_code=404,detail="account_not_found")
        if active_ban(db,account_id):
            raise HTTPException(status_code=409,detail="account_banned")
        if account_id in merged_account_archives(db):
            raise HTTPException(status_code=409,detail="merged_account_role_locked")
        if account_id in global_admin_ids():
            raise HTTPException(status_code=403,detail="cannot_change_global_admin")
        if payload.role=="participant":
            owns=db.query(EventOwnership).filter(EventOwnership.owner_account_id==account_id).first()
            if owns:
                raise HTTPException(status_code=409,detail="organizer_still_owns_events")
        record=db.query(WebAccountRole).filter(WebAccountRole.account_id==account_id).first()
        if record:
            record.role=payload.role
        else:
            db.add(WebAccountRole(account_id=account_id,role=payload.role))
        db.add(AccountAdminAudit(actor_account_id=_admin.id,target_account_id=target.id,
                                 action="grant_"+payload.role))
        db.commit()
        return {"account_id":account_id,"role":payload.role}
