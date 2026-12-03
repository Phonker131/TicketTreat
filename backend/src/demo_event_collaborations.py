"""Explicit collaboration between independent verified organizer identities.

Being invited does not grant access. Acceptance links an event to a second
organization for public discovery; it does not delegate owner, finance, guest
data, check-in, team, or administrative permissions. Those remain separately
authorized by their existing server-side checks.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import Depends, Header, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import CheckConstraint, Column, DateTime, ForeignKey, Integer, String
from sqlalchemy.orm import Session

from db.base import Base

INVITATION_TTL = timedelta(days=14)
MAX_COORGANIZERS = 4


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def aware(value: datetime) -> datetime:
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


class EventCollaboration(Base):
    __tablename__ = "tt_event_collaborations"
    __table_args__ = (
        CheckConstraint("status IN ('invited', 'active', 'declined', 'revoked')", name="ck_tt_event_collaboration_status"),
    )

    event_id = Column(Integer, ForeignKey("events.id", ondelete="CASCADE"), primary_key=True)
    organization_account_id = Column(Integer, ForeignKey("demo_web_accounts.id", ondelete="CASCADE"), primary_key=True)
    invited_by_account_id = Column(Integer, nullable=False)
    status = Column(String(16), nullable=False, default="invited")
    invited_at = Column(DateTime(timezone=True), nullable=False)
    accepted_at = Column(DateTime(timezone=True), nullable=True)
    ended_at = Column(DateTime(timezone=True), nullable=True)


class EventCollaborationAudit(Base):
    __tablename__ = "tt_event_collaboration_audit"
    id = Column(Integer, primary_key=True)
    event_id = Column(Integer, nullable=False, index=True)
    organization_account_id = Column(Integer, nullable=False)
    actor_account_id = Column(Integer, nullable=False)
    action = Column(String(16), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=now_utc)


class InviteOrganizer(BaseModel):
    organizer_slug: str = Field(min_length=3, max_length=75)


def active_partner_ids(db: Session, event_id: int) -> list[int]:
    """Validated identities only; a banned/demoted org is not a partner."""
    from demo_organizer_teams import valid_owner

    from demo_roles import EventOwnership
    owner = db.get(EventOwnership, event_id)
    rows = db.query(EventCollaboration.organization_account_id).filter(
        EventCollaboration.event_id == event_id,
        EventCollaboration.status == "active",
    ).order_by(EventCollaboration.organization_account_id).all()
    return [int(account_id) for (account_id,) in rows
            if (owner is None or int(account_id) != owner.owner_account_id)
            and valid_owner(db, int(account_id))]


def has_active_collaboration(db: Session, event_id: int) -> bool:
    return bool(active_partner_ids(db, event_id))


def _log(db: Session, row: EventCollaboration, actor_id: int, action: str) -> None:
    db.add(EventCollaborationAudit(
        event_id=row.event_id, organization_account_id=row.organization_account_id,
        actor_account_id=actor_id, action=action,
    ))


def _row_dict(db: Session, row: EventCollaboration) -> dict:
    from demo_organizer_profiles import OrganizerPublicProfile

    profile = db.get(OrganizerPublicProfile, row.organization_account_id)
    return {
        "event_id": row.event_id,
        "organization_account_id": row.organization_account_id,
        "organizer_slug": profile.slug if profile and profile.published else None,
        "organizer_name": profile.display_name if profile and profile.published else "Organizer",
        "status": row.status,
        "invited_at": aware(row.invited_at).isoformat(),
        "expires_at": (aware(row.invited_at) + INVITATION_TTL).isoformat() if row.status == "invited" else None,
    }


def _ensure_direct_owner(db: Session, event_id: int, account) -> int:
    from demo_roles import EventOwnership, role_for

    owner = db.get(EventOwnership, event_id)
    if owner is None:
        raise HTTPException(404, "event_not_found")
    if owner.owner_account_id != account.id and role_for(db, account) != "global_admin":
        raise HTTPException(403, "event_owner_only")
    return int(owner.owner_account_id)


def _ensure_target(db: Session, account_id: int) -> None:
    from demo_organizer_teams import valid_owner

    if not valid_owner(db, account_id):
        raise HTTPException(403, "verified_organizer_required")


def _forbid_financial_history(db: Session, event_id: int) -> None:
    """Existing money must not silently acquire a new legal beneficiary."""
    from demo_paid_reservations import PaidReservation
    from demo_stripe_payments import StripeCheckoutAttempt

    if db.query(StripeCheckoutAttempt.attempt_id).filter(StripeCheckoutAttempt.event_id == event_id).first():
        raise HTTPException(409, "stripe_financial_history_locked")
    exists = db.query(PaidReservation.id).filter(
        PaidReservation.event_id == event_id,
        PaidReservation.status.in_(["pending", "confirmed"]),
    ).first()
    if exists:
        raise HTTPException(409, "paid_reservations_must_be_resolved_first")
    # Registration-only tickets on paid events still imply a financial
    # arrangement between guests and the original organizer.
    from main import DemoTicket, Event, price_decimal
    event = db.get(Event, event_id)
    if event is not None and price_decimal(event.price) > 0:
        existing_ticket = db.query(DemoTicket.id).filter(
            DemoTicket.event_id == event_id,
            DemoTicket.ticket_status == "active",
        ).first()
        if existing_ticket:
            raise HTTPException(409, "existing_paid_event_tickets_must_be_resolved_first")


def install_event_collaborations_api(app, get_db, main):
    from demo_roles import EventOwnership, account_lookup, ensure_manage
    from demo_organizer_profiles import OrganizerPublicProfile, SLUG, is_public

    def signed_in(authorization: str | None = Header(default=None),
                  db: Session = Depends(get_db)):
        return account_lookup(db, authorization)

    @app.get("/demo/manage/collaborations")
    def dashboard(account=Depends(signed_in), db: Session = Depends(get_db)):
        """Invitation inbox + events owned by/actively shared with this account."""
        _ensure_target(db, account.id)
        incoming = db.query(EventCollaboration).filter(
            EventCollaboration.organization_account_id == account.id,
            EventCollaboration.status.in_(["invited", "active"]),
        ).order_by(EventCollaboration.invited_at.desc()).limit(250).all()
        owned_ids = db.query(EventOwnership.event_id).filter(
            EventOwnership.owner_account_id == account.id,
        ).all()
        outgoing = db.query(EventCollaboration).filter(
            EventCollaboration.event_id.in_([event_id for (event_id,) in owned_ids]),
            EventCollaboration.status.in_(["invited", "active"]),
        ).order_by(EventCollaboration.invited_at.desc()).limit(250).all() if owned_ids else []

        def display(row):
            event = db.get(main.Event, row.event_id)
            owner = db.get(EventOwnership, row.event_id)
            owner_profile = db.get(OrganizerPublicProfile, owner.owner_account_id) if owner else None
            owner_name = (owner_profile.display_name if owner_profile and is_public(db, owner_profile)
                          else "Organizer")
            return {**_row_dict(db, row), "event_title": event.title if event else "Event",
                    "owner_organizer_name": owner_name}

        return {
            "incoming": [display(row) for row in incoming if row.status != "invited" or aware(row.invited_at) + INVITATION_TTL > now_utc()],
            "outgoing": [display(row) for row in outgoing],
        }

    @app.get("/demo/manage/events/{event_id}/collaborations")
    def list_event_collaborators(event_id: int, account=Depends(signed_in), db: Session = Depends(get_db)):
        ensure_manage(db, account)
        _ensure_direct_owner(db, event_id, account)
        rows = db.query(EventCollaboration).filter(
            EventCollaboration.event_id == event_id,
        ).order_by(EventCollaboration.organization_account_id).all()
        return [_row_dict(db, row) for row in rows]

    @app.post("/demo/manage/events/{event_id}/collaborations", status_code=201)
    def invite(event_id: int, payload: InviteOrganizer, account=Depends(signed_in),
               db: Session = Depends(get_db)):
        ensure_manage(db, account)
        if not SLUG.fullmatch(payload.organizer_slug):
            raise HTTPException(422, "invalid_organizer_slug")
        # Serialize the per-event cap with concurrent invitations.
        event = db.query(main.Event).filter(main.Event.id == event_id).with_for_update().first()
        if event is None:
            raise HTTPException(404, "event_not_found")
        if event.is_cancelled:
            raise HTTPException(409, "event_is_cancelled")
        owner_id = _ensure_direct_owner(db, event_id, account)
        from demo_stripe_payments import StripeCheckoutAttempt
        if db.query(StripeCheckoutAttempt.attempt_id).filter(StripeCheckoutAttempt.event_id == event_id).first():
            raise HTTPException(409, "stripe_financial_history_locked")
        _ensure_target(db, owner_id)
        profile = db.query(OrganizerPublicProfile).filter(
            OrganizerPublicProfile.slug == payload.organizer_slug,
        ).first()
        if profile is None or not is_public(db, profile) or profile.account_id == owner_id:
            raise HTTPException(422, "published_other_organizer_required")
        _ensure_target(db, profile.account_id)
        existing = db.get(EventCollaboration, (event_id, profile.account_id))
        if existing and existing.status == "active":
            raise HTTPException(409, "organizer_already_collaborating")
        if existing and existing.status == "invited" and aware(existing.invited_at) + INVITATION_TTL > now_utc():
            raise HTTPException(409, "organizer_already_invited")
        # Revoking and re-inviting must not become an email/Telegram spam tool.
        if existing and aware(existing.invited_at) + timedelta(days=1) > now_utc():
            raise HTTPException(429, "collaboration_invitation_cooldown")
        recent_invitations = db.query(EventCollaborationAudit.id).filter(
            EventCollaborationAudit.event_id == event_id,
            EventCollaborationAudit.action == "invite",
            EventCollaborationAudit.created_at > now_utc() - timedelta(days=1),
        ).count()
        if recent_invitations >= 8:
            raise HTTPException(429, "collaboration_invitation_rate_limited")
        current = db.query(EventCollaboration).filter(
            EventCollaboration.event_id == event_id,
            EventCollaboration.status == "active",
        ).count()
        pending = db.query(EventCollaboration).filter(
            EventCollaboration.event_id == event_id,
            EventCollaboration.status == "invited",
        ).all()
        pending_count = sum(aware(row.invited_at) + INVITATION_TTL > now_utc() for row in pending)
        if current + pending_count >= MAX_COORGANIZERS:
            raise HTTPException(409, "collaboration_limit_reached")
        instant = now_utc()
        row = existing or EventCollaboration(event_id=event_id, organization_account_id=profile.account_id)
        if existing is None:
            db.add(row)
        row.invited_by_account_id = account.id
        row.status = "invited"
        row.invited_at = instant
        row.accepted_at = None
        row.ended_at = None
        _log(db, row, account.id, "invite")
        # The inbox is authoritative even when optional notifications are off.
        from demo_accounts import WebAccount
        from demo_email import queue_email
        target = db.get(WebAccount, profile.account_id)
        if target is not None:
            queue_email(db, kind="event_collab_invite",
                        event_key=f"collab:{event_id}:{target.id}:{int(instant.timestamp()*1000000)}",
                        recipient=target.email, language="cs")
            queue_invitation_telegram(db, event_id, target, instant)
        db.commit()
        return _row_dict(db, row)

    @app.post("/demo/manage/collaborations/{event_id}/accept")
    def accept(event_id: int, account=Depends(signed_in), db: Session = Depends(get_db)):
        _ensure_target(db, account.id)
        event = db.query(main.Event).filter(main.Event.id == event_id).with_for_update().first()
        if event is None:
            raise HTTPException(404, "event_not_found")
        row = db.query(EventCollaboration).filter(
            EventCollaboration.event_id == event_id,
            EventCollaboration.organization_account_id == account.id,
        ).with_for_update().first()
        if row is None or row.status != "invited":
            raise HTTPException(404, "collaboration_invitation_not_found")
        if aware(row.invited_at) + INVITATION_TTL <= now_utc():
            raise HTTPException(410, "collaboration_invitation_expired")
        owner_id = _ensure_direct_owner_id(db, event_id)
        _ensure_target(db, owner_id)
        profile = db.get(OrganizerPublicProfile, account.id)
        if profile is None or not is_public(db, profile):
            raise HTTPException(403, "published_organizer_profile_required")
        _forbid_financial_history(db, event_id)
        row.status = "active"
        row.accepted_at = now_utc()
        _log(db, row, account.id, "accept")
        db.commit()
        return {"status": "active"}

    @app.post("/demo/manage/collaborations/{event_id}/decline")
    def decline(event_id: int, account=Depends(signed_in), db: Session = Depends(get_db)):
        row = db.query(EventCollaboration).filter(
            EventCollaboration.event_id == event_id,
            EventCollaboration.organization_account_id == account.id,
        ).with_for_update().first()
        if row is None or row.status != "invited":
            raise HTTPException(404, "collaboration_invitation_not_found")
        row.status = "declined"
        row.ended_at = now_utc()
        _log(db, row, account.id, "decline")
        db.commit()
        return {"status": "declined"}

    @app.delete("/demo/manage/events/{event_id}/collaborations/{organization_id}")
    def revoke(event_id: int, organization_id: int, account=Depends(signed_in),
               db: Session = Depends(get_db)):
        row = db.query(EventCollaboration).filter(
            EventCollaboration.event_id == event_id,
            EventCollaboration.organization_account_id == organization_id,
        ).with_for_update().first()
        if row is None or row.status not in {"active", "invited"}:
            raise HTTPException(404, "collaboration_not_found")
        if account.id != organization_id:
            ensure_manage(db, account)
            _ensure_direct_owner(db, event_id, account)
        row.status = "revoked"
        row.ended_at = now_utc()
        _log(db, row, account.id, "leave" if account.id == organization_id else "revoke")
        db.commit()
        return {"status": "revoked"}


def _ensure_direct_owner_id(db: Session, event_id: int) -> int:
    from demo_roles import EventOwnership

    row = db.get(EventOwnership, event_id)
    if row is None:
        raise HTTPException(404, "event_not_found")
    return int(row.owner_account_id)


def render_invitation_email(row, db: Session) -> dict | None:
    """Revalidate pending access when the background email worker sends."""
    import os
    from demo_email import email_shell, COPY
    from demo_accounts import WebAccount

    try:
        _, event_id, org_id, timestamp = row.event_key.split(":")
        event_id, org_id, timestamp = int(event_id), int(org_id), int(timestamp)
    except (ValueError, AttributeError):
        return None
    from main import Event
    collaboration = db.get(EventCollaboration, (event_id, org_id))
    event = db.get(Event, event_id)
    target = db.get(WebAccount, org_id)
    if not collaboration or not event or not target or target.email.casefold() != row.recipient.casefold():
        return None
    if (collaboration.status != "invited"
            or int(aware(collaboration.invited_at).timestamp() * 1000000) != timestamp
            or aware(collaboration.invited_at) + INVITATION_TTL <= now_utc()):
        return None
    from demo_organizer_teams import valid_owner
    if not valid_owner(db, org_id):
        return None
    locale = "cs" if row.language == "cs" else "en"
    subject = ("Pozvánka ke spolupráci — " if locale == "cs" else "Event collaboration invitation — ") + event.title[:140]
    title = "Pozvánka ke společné akci" if locale == "cs" else "Invitation to co-organize"
    lead = ("Jiný pořadatel vás pozval ke spolupráci na akci. Pozvánku můžete přijmout nebo odmítnout ve svém účtu TicketTreat. Přijetí vám neposkytuje přístup k platbám ani seznamům hostů."
            if locale == "cs" else "Another organizer invited you to co-organize an event. Review and accept or decline in your TicketTreat account. Acceptance does not grant payment or guest-list access.")
    base = os.getenv("WEB_APP_URL", "").rstrip("/")
    if not base.startswith("https://"):
        base = "https://tickettreat.eu"
    link = f"{base}/admin/collaborations"
    return {"from": os.environ["EMAIL_FROM"].strip(), "to": [row.recipient],
            "subject": subject,
            "html": email_shell(title, lead, "", link,
                "Otevřít pozvánku" if locale == "cs" else "Review invitation", "",
                COPY[locale]["footer"], locale),
            "text": f"{title}\n{lead}\nEvent: {event.title[:180]}\n{link}"}


def queue_invitation_telegram(db: Session, event_id: int, target, instant: datetime) -> None:
    """Signed Telegram account linkage only. Never use user-provided chat IDs."""
    from demo_telegram_notifications import configured, _insert_rows
    from demo_telegram import DemoTelegramIdentity

    if not configured() or target.guest_id is None:
        return
    identity = db.query(DemoTelegramIdentity).filter(
        DemoTelegramIdentity.guest_id == target.guest_id).first()
    if identity is None:
        return
    _insert_rows(db, [{
        "event_key": f"collab:{event_id}:{target.id}:{int(instant.timestamp()*1000000)}",
        "kind": "event_collab", "telegram_id": int(identity.telegram_id),
        "event_id": event_id, "notice_id": None,
        "language": "cs", "state": "pending", "attempts": 0,
        "next_attempt_at": instant,
    }])


def render_invitation_telegram(db: Session, row, event) -> tuple[str, dict] | None:
    import html
    import os
    from demo_accounts import WebAccount
    from demo_telegram import DemoTelegramIdentity
    from demo_organizer_teams import valid_owner

    try:
        _, event_id, org_id, timestamp = row.event_key.split(":")
        event_id, org_id, timestamp = int(event_id), int(org_id), int(timestamp)
    except (ValueError, AttributeError):
        return None
    target = db.get(WebAccount, org_id)
    invitation = db.get(EventCollaboration, (event_id, org_id))
    if not event or event.id != event_id or not target or not invitation or not valid_owner(db, org_id):
        return None
    if (invitation.status != "invited"
            or int(aware(invitation.invited_at).timestamp() * 1000000) != timestamp
            or aware(invitation.invited_at) + INVITATION_TTL <= now_utc()):
        return None
    identity = db.query(DemoTelegramIdentity).filter(
        DemoTelegramIdentity.guest_id == target.guest_id,
        DemoTelegramIdentity.telegram_id == row.telegram_id).first()
    if identity is None:
        return None
    url = os.getenv("WEB_APP_URL", "").rstrip("/")
    if not url.startswith("https://"):
        url = "https://tickettreat.eu"
    locale_cs = row.language == "cs"
    title = "Pozvánka ke společné akci" if locale_cs else "Event collaboration invitation"
    action = "Otevřít pozvánku" if locale_cs else "Review invitation"
    text = f"<b>{html.escape(title)}</b>\n🎟 {html.escape(str(event.title or 'Event')[:180])}"
    return text, {"inline_keyboard": [[{"text": action, "url": url + "/admin/collaborations"}]]}
