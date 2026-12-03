"""TEST-ONLY allocation approvals for event collaborators.

No API in this module creates a charge, captures funds, sends payout details,
or transfers money. A production settlement integration requires separate
legal, merchant-of-record, KYC, webhook, and reconciliation review.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone

from fastapi import Depends, Header, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import (CheckConstraint, Column, DateTime, ForeignKey, Integer,
                        String, UniqueConstraint)
from sqlalchemy.orm import Session

from collaboration_split import allocate_minor_units, equal_shares, settlement_preview
from db.base import Base


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


class EventSplitVersion(Base):
    __tablename__ = "tt_event_split_versions"
    __table_args__ = (
        UniqueConstraint("event_id", "version", name="uq_tt_event_split_event_version"),
        CheckConstraint("status IN ('pending', 'approved', 'rejected')", name="ck_tt_event_split_status"),
    )
    id = Column(Integer, primary_key=True)
    event_id = Column(Integer, ForeignKey("events.id", ondelete="CASCADE"), nullable=False, index=True)
    version = Column(Integer, nullable=False)
    membership_fingerprint = Column(String(64), nullable=False)
    status = Column(String(16), nullable=False, default="pending")
    proposed_by_account_id = Column(Integer, nullable=False)
    proposed_at = Column(DateTime(timezone=True), nullable=False)
    approved_at = Column(DateTime(timezone=True), nullable=True)


class EventSplitShare(Base):
    __tablename__ = "tt_event_split_shares"
    split_version_id = Column(Integer, ForeignKey("tt_event_split_versions.id", ondelete="CASCADE"), primary_key=True)
    organization_account_id = Column(Integer, nullable=False, primary_key=True)
    basis_points = Column(Integer, nullable=False)
    __table_args__ = (CheckConstraint("basis_points > 0 AND basis_points <= 10000", name="ck_tt_split_share_bps"),)


class EventSplitApproval(Base):
    __tablename__ = "tt_event_split_approvals"
    split_version_id = Column(Integer, ForeignKey("tt_event_split_versions.id", ondelete="CASCADE"), primary_key=True)
    organization_account_id = Column(Integer, nullable=False, primary_key=True)
    approved_at = Column(DateTime(timezone=True), nullable=False)


class EventSplitAudit(Base):
    __tablename__ = "tt_event_split_audit"
    id = Column(Integer, primary_key=True)
    event_id = Column(Integer, nullable=False, index=True)
    split_version_id = Column(Integer, nullable=False)
    actor_account_id = Column(Integer, nullable=False)
    action = Column(String(24), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False)


class SplitShareInput(BaseModel):
    organization_account_id: int = Field(gt=0)
    basis_points: int = Field(gt=0, le=10000)


class SplitProposalInput(BaseModel):
    shares: list[SplitShareInput] = Field(min_length=2, max_length=5)


class SplitPreviewInput(BaseModel):
    amount_minor: int = Field(ge=0, le=100_000_000)

class SplitDecisionInput(BaseModel):
    # A click must refer to the exact proposal the organizer saw, never
    # whichever proposal happens to be latest when the request arrives.
    proposal_id: int = Field(gt=0)
    confirm: bool = Field(strict=True)


class ModelASettlementPreviewInput(BaseModel):
    gross_minor: int = Field(strict=True, ge=0, le=100_000_000)
    refund_minor: int = Field(strict=True, ge=0, le=100_000_000)
    fee_minor: int = Field(strict=True, ge=0, le=100_000_000)
    expense_minor: int = Field(strict=True, ge=0, le=100_000_000)
    reserve_minor: int = Field(strict=True, ge=0, le=100_000_000)
    dispute_loss_minor: int = Field(default=0, strict=True, ge=0, le=100_000_000)



def membership(db: Session, event_id: int) -> tuple[list[int], str]:
    """Membership version includes invitations' acceptance timestamps.

    Revocation and later reacceptance invalidate all earlier approvals even
    when the same organizations are members again.
    """
    from demo_event_collaborations import EventCollaboration, _ensure_direct_owner_id, aware
    from demo_organizer_teams import valid_owner

    owner = _ensure_direct_owner_id(db, event_id)
    if not valid_owner(db, owner):
        raise HTTPException(409, "organizer_not_verified")
    collaborators = db.query(EventCollaboration).filter(
        EventCollaboration.event_id == event_id, EventCollaboration.status == "active"
    ).order_by(EventCollaboration.organization_account_id).all()
    identities: dict[int, str] = {owner: "primary"}
    for row in collaborators:
        if row.organization_account_id != owner and valid_owner(db, row.organization_account_id):
            if row.accepted_at is None:
                raise HTTPException(409, "collaboration_invalid")
            identities[row.organization_account_id] = aware(row.accepted_at).isoformat()
    if len(identities) < 2:
        raise HTTPException(409, "active_collaboration_required")
    if len(identities) > 5:
        raise HTTPException(409, "collaboration_limit_reached")
    encoded = json.dumps(sorted(identities.items()), separators=(",", ":"))
    return sorted(identities), hashlib.sha256(encoded.encode()).hexdigest()


def _signer(db: Session, event_id: int, account_id: int) -> tuple[list[int], str]:
    ids, fingerprint = membership(db, event_id)
    if account_id not in ids:
        raise HTTPException(403, "split_signer_required")
    return ids, fingerprint


def _latest(db: Session, event_id: int) -> EventSplitVersion | None:
    return db.query(EventSplitVersion).filter(EventSplitVersion.event_id == event_id).order_by(
        EventSplitVersion.version.desc()).first()


def _split_dict(db: Session, row: EventSplitVersion, fingerprint: str) -> dict:
    from demo_organizer_profiles import OrganizerPublicProfile
    shares = db.query(EventSplitShare).filter(EventSplitShare.split_version_id == row.id).order_by(
        EventSplitShare.organization_account_id).all()
    approved_ids = set(v[0] for v in db.query(EventSplitApproval.organization_account_id).filter(
        EventSplitApproval.split_version_id == row.id).all())
    def label(account_id: int) -> str:
        profile = db.get(OrganizerPublicProfile, account_id)
        return profile.display_name if profile and profile.published else "Organizer"
    return {
        "id": row.id, "event_id": row.event_id, "version": row.version,
        "status": row.status, "membership_current": row.membership_fingerprint == fingerprint,
        "shares": [{"organization_account_id": share.organization_account_id,
                    "organizer_name": label(share.organization_account_id),
                    "basis_points": share.basis_points,
                    "approved": share.organization_account_id in approved_ids} for share in shares],
        "proposed_at": row.proposed_at.isoformat(),
        "approved_at": row.approved_at.isoformat() if row.approved_at else None,
    }


def _audit(db: Session, row: EventSplitVersion, account_id: int, action: str) -> None:
    db.add(EventSplitAudit(event_id=row.event_id, split_version_id=row.id,
                           actor_account_id=account_id, action=action, created_at=now_utc()))


def _lock_event(db: Session, main, event_id: int):
    event = db.query(main.Event).filter(main.Event.id == event_id).with_for_update().first()
    if event is None:
        raise HTTPException(404, "event_not_found")
    if event.is_cancelled:
        raise HTTPException(409, "event_is_cancelled")
    return event


def _validate_current(row: EventSplitVersion | None, fingerprint: str) -> EventSplitVersion:
    if row is None:
        raise HTTPException(404, "split_proposal_not_found")
    if row.membership_fingerprint != fingerprint:
        raise HTTPException(409, "split_membership_changed")
    return row


def propose(db: Session, main, event_id: int, account_id: int,
            requested: list[SplitShareInput] | None = None) -> dict:
    _lock_event(db, main, event_id)
    identities, fingerprint = _signer(db, event_id, account_id)
    if requested is None:
        shares = equal_shares(identities)
    else:
        shares = {part.organization_account_id: part.basis_points for part in requested}
        if len(shares) != len(requested) or sorted(shares) != identities:
            raise HTTPException(422, "split_participants_mismatch")
        try:
            allocate_minor_units(10000, shares)
        except ValueError:
            raise HTTPException(422, "split_shares_invalid") from None
    from demo_event_collaborations import _forbid_financial_history
    _forbid_financial_history(db, event_id)
    previous = _latest(db, event_id)
    if previous and previous.status == "pending" and previous.membership_fingerprint == fingerprint:
        raise HTTPException(409, "split_proposal_pending")
    row = EventSplitVersion(event_id=event_id, version=previous.version + 1 if previous else 1,
                            membership_fingerprint=fingerprint, status="pending",
                            proposed_by_account_id=account_id, proposed_at=now_utc())
    db.add(row)
    db.flush()
    db.add_all(EventSplitShare(split_version_id=row.id, organization_account_id=org,
                               basis_points=bps) for org, bps in shares.items())
    _audit(db, row, account_id, "propose")
    db.commit()
    return _split_dict(db, row, fingerprint)


def decide(db: Session, main, event_id: int, account_id: int, approve: bool,
           proposal_id: int, confirm: bool) -> dict:
    _lock_event(db, main, event_id)
    ids, fingerprint = _signer(db, event_id, account_id)
    row = _validate_current(_latest(db, event_id), fingerprint)
    if row.id != proposal_id:
        raise HTTPException(409, "split_proposal_changed")
    if confirm is not True:
        raise HTTPException(422, "split_confirmation_required")
    if row.status != "pending":
        raise HTTPException(409, "split_proposal_not_pending")
    approved = db.get(EventSplitApproval, (row.id, account_id))
    if approved and approve:
        return _split_dict(db, row, fingerprint)
    if not approve:
        row.status = "rejected"
        _audit(db, row, account_id, "reject")
    else:
        db.add(EventSplitApproval(split_version_id=row.id,
                                  organization_account_id=account_id, approved_at=now_utc()))
        db.flush()
        confirmed = set(v[0] for v in db.query(EventSplitApproval.organization_account_id).filter(
            EventSplitApproval.split_version_id == row.id).all())
        if confirmed == set(ids):
            row.status = "approved"
            row.approved_at = now_utc()
        _audit(db, row, account_id, "approve")
    db.commit()
    return _split_dict(db, row, fingerprint)


def preview(db: Session, event_id: int, account_id: int, amount_minor: int) -> dict:
    _, fingerprint = _signer(db, event_id, account_id)
    row = _validate_current(_latest(db, event_id), fingerprint)
    if row.status != "approved":
        raise HTTPException(409, "split_unapproved")
    parts = db.query(EventSplitShare).filter(EventSplitShare.split_version_id == row.id).all()
    allocations = allocate_minor_units(amount_minor, {
        part.organization_account_id: part.basis_points for part in parts})
    return {"test_only": True, "payment_enabled": False, "split_version_id": row.id,
            "amount_minor": amount_minor,
            "allocations": [{"organization_account_id": org, "amount_minor": value}
                            for org, value in sorted(allocations.items())]}


def install_collaboration_finance_test_api(app, get_db, main):
    """Private sandbox planning API, with no route leading to Stripe or checkout."""
    from demo_roles import account_lookup

    def authenticated(authorization: str | None = Header(default=None),
                      db: Session = Depends(get_db)):
        return account_lookup(db, authorization)

    @app.get("/demo/manage/events/{event_id}/collaboration-split")
    def get_split(event_id: int, db: Session = Depends(get_db), account=Depends(authenticated)):
        from demo_organizer_profiles import OrganizerPublicProfile
        ids, fingerprint = _signer(db, event_id, account.id)
        row = _latest(db, event_id)
        return {"test_only": True, "payment_enabled": False,
                "default_shares": [{"organization_account_id": org,
                                    "organizer_name": (db.get(OrganizerPublicProfile, org).display_name
                                        if db.get(OrganizerPublicProfile, org) else "Organizer"),
                                    "basis_points": bps}
                                   for org, bps in equal_shares(ids).items()],
                "proposal": _split_dict(db, row, fingerprint) if row else None}

    @app.post("/demo/manage/events/{event_id}/collaboration-split/default", status_code=201)
    def create_default(event_id: int, db: Session = Depends(get_db), account=Depends(authenticated)):
        return propose(db, main, event_id, account.id)

    @app.post("/demo/manage/events/{event_id}/collaboration-split", status_code=201)
    def create_custom(event_id: int, body: SplitProposalInput, db: Session = Depends(get_db),
                      account=Depends(authenticated)):
        return propose(db, main, event_id, account.id, body.shares)

    @app.post("/demo/manage/events/{event_id}/collaboration-split/approve")
    def approve_split(event_id: int, body: SplitDecisionInput, db: Session = Depends(get_db),
                      account=Depends(authenticated)):
        return decide(db, main, event_id, account.id, True, body.proposal_id, body.confirm)

    @app.post("/demo/manage/events/{event_id}/collaboration-split/reject")
    def reject_split(event_id: int, body: SplitDecisionInput, db: Session = Depends(get_db),
                     account=Depends(authenticated)):
        return decide(db, main, event_id, account.id, False, body.proposal_id, body.confirm)

    @app.post("/demo/manage/events/{event_id}/collaboration-split/preview")
    def preview_split(event_id: int, body: SplitPreviewInput, db: Session = Depends(get_db),
                      account=Depends(authenticated)):
        return preview(db, event_id, account.id, body.amount_minor)


    @app.post("/demo/manage/events/{event_id}/collaboration-split/model-a-preview")
    def model_a_preview(event_id: int, body: ModelASettlementPreviewInput,
                        db: Session = Depends(get_db), account=Depends(authenticated)):
        ids, fingerprint = _signer(db, event_id, account.id)
        row = _validate_current(_latest(db, event_id), fingerprint)
        if row.status != "approved":
            raise HTTPException(409, "split_unapproved")
        parts = db.query(EventSplitShare).filter(EventSplitShare.split_version_id == row.id).all()
        approvals = {v[0] for v in db.query(EventSplitApproval.organization_account_id).filter(
            EventSplitApproval.split_version_id == row.id).all()}
        shares = {part.organization_account_id: part.basis_points for part in parts}
        if set(shares) != set(ids) or approvals != set(ids):
            raise HTTPException(409, "split_unapproved")
        try:
            quote = settlement_preview(**body.model_dump(), shares=shares)
        except ValueError:
            raise HTTPException(422, "invalid_settlement_amount") from None
        return {"test_only": True, "payment_enabled": False, "inputs_verified": False,
                "split_version_id": row.id, **quote}
