# TICKETTREAT CRITICAL — OWNER REVIEW REQUIRED
# Privileged MFA TOTP, encrypted factor secrets and session elevation. Never add bypasses.
# Do not change casually: open a PR, obtain @Phonker131 approval, run
# relevant security/DB tests and document rollback or migration risk.
# See docs/CRITICAL_CODE_AREAS.md. Comments do not enforce permissions.
"""TOTP multifactor authentication for privileged website accounts.

This module protects server-side organizer/admin APIs using a per-session
MFA elevation. Secrets are encrypted with a distinct Fernet key in PostgreSQL.
There are no bypass/recovery codes: losing a factor requires manual identity
proofing by an authorized operator, not a self-service secret reset.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import os
import secrets
import struct
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import quote

from cryptography.fernet import Fernet, InvalidToken
from fastapi import Depends, Header, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import Column, DateTime, ForeignKey, Integer, LargeBinary, String
from sqlalchemy.orm import Session

from db.base import Base
from demo_security_mode import security_enabled
from demo_accounts import WebAccount, WebSession, token_hash
from demo_auth_security import guard_rate, record_rate, verify_password

STEP_SECONDS = 30
ASSURANCE_HOURS = 12
DEVICE_ENROLL_MINUTES = 10
MAX_ORGANIZER_FACTORS = 3  # Primary factor plus up to two separately generated devices.


class MFAFactor(Base):
    __tablename__ = "demo_mfa_factors"
    account_id = Column(Integer, primary_key=True)
    encrypted_secret = Column(LargeBinary, nullable=False)
    enabled_at = Column(DateTime(timezone=True), nullable=True)
    last_counter = Column(Integer, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False)


class MFASession(Base):
    __tablename__ = "demo_mfa_sessions"
    session_hash = Column(String(64), primary_key=True)
    account_id = Column(Integer, nullable=False, index=True)
    verified_until = Column(DateTime(timezone=True), nullable=False)


class MFAExtraDevice(Base):
    """Independent TOTP key; legacy primary records remain unchanged."""
    __tablename__ = "demo_mfa_extra_devices"
    id = Column(Integer, primary_key=True, autoincrement=True)
    account_id = Column(Integer, ForeignKey("demo_web_accounts.id", ondelete="CASCADE"), nullable=False, index=True)
    label = Column(String(48), nullable=False)
    encrypted_secret = Column(LargeBinary, nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False)
    enabled_at = Column(DateTime(timezone=True), nullable=True)
    last_counter = Column(Integer, nullable=True)
    enrollment_session_hash = Column(String(64), nullable=True)
    enrollment_expires_at = Column(DateTime(timezone=True), nullable=True)


class MFADeviceAudit(Base):
    __tablename__ = "demo_mfa_device_audit"
    id = Column(Integer, primary_key=True, autoincrement=True)
    account_id = Column(Integer, nullable=False, index=True)
    device_id = Column(Integer, nullable=True)
    action = Column(String(32), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False)


class PasswordProof(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)


class TOTPProof(BaseModel):
    code: str = Field(pattern=r"^\d{6}$")


class ExtraDeviceStart(BaseModel):
    label: str = Field(min_length=1, max_length=48)
    current_password: str = Field(min_length=1, max_length=128)
    existing_code: str = Field(pattern=r"^\d{6}$")


class ExtraDeviceConfirm(BaseModel):
    device_id: int = Field(gt=0)
    code: str = Field(pattern=r"^\d{6}$")


class ExtraDeviceRemove(BaseModel):
    device: str = Field(min_length=1, max_length=24)
    current_password: str = Field(min_length=1, max_length=128)
    other_device_code: str = Field(pattern=r"^\d{6}$")


def utc(value: datetime) -> datetime:
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def cipher() -> Fernet:
    key = os.getenv("MFA_ENCRYPTION_KEY", "").strip()
    if not key:
        raise HTTPException(status_code=503, detail="mfa_key_not_configured")
    try:
        return Fernet(key.encode("ascii"))
    except (ValueError, TypeError):
        raise HTTPException(status_code=503, detail="mfa_key_invalid") from None


def session_for(db: Session, authorization: str | None) -> tuple[WebAccount, WebSession]:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(401, "login_required")
    raw = authorization[7:].strip()
    if not 30 <= len(raw) <= 160:
        raise HTTPException(401, "invalid_session")
    session=db.query(WebSession).filter(WebSession.token_hash == token_hash(raw)).first()
    if session is None or utc(session.expires_at) <= datetime.now(timezone.utc):
        raise HTTPException(401, "invalid_session")
    account=db.query(WebAccount).filter(WebAccount.id == session.account_id).first()
    if account is None:
        raise HTTPException(401, "invalid_session")
    from demo_observability import verified_account
    verified_account(account.id)
    from demo_account_bans import require_account_active
    require_account_active(db, account)
    return account,session


def _code(secret: bytes, counter: int) -> str:
    digest=hmac.new(secret,struct.pack(">Q",counter),hashlib.sha1).digest()
    offset=digest[-1] & 0x0F
    number=(int.from_bytes(digest[offset:offset+4],"big") & 0x7fffffff) % 1_000_000
    return f"{number:06d}"


def match_counter(secret: bytes, candidate: str, now: int | None = None, after: int = -1) -> int | None:
    current=(int(time.time()) if now is None else now)//STEP_SECONDS
    for counter in (current-1,current,current+1):
        if counter > after and counter>=0 and hmac.compare_digest(_code(secret,counter),candidate):
            return counter
    return None


def _active_extra_devices(db: Session, account_id: int, *, lock: bool = False):
    rows = (db.query(MFAExtraDevice)
            .filter(MFAExtraDevice.account_id == account_id,
                    MFAExtraDevice.enabled_at.isnot(None))
            .order_by(MFAExtraDevice.id))
    return (rows.with_for_update() if lock else rows).all()


def _match_active_factor(db: Session, primary: MFAFactor, code: str, *, exclude: str | None = None):
    """Consume a code from one eligible key, with a separate replay counter per key."""
    factors = []
    if primary.enabled_at is not None and exclude != "primary":
        factors.append(("primary", primary))
    factors.extend((str(row.id), row) for row in _active_extra_devices(db, primary.account_id, lock=True)
                   if str(row.id) != exclude)
    for device_id, factor in factors:
        try:
            secret = cipher().decrypt(factor.encrypted_secret)
        except InvalidToken:
            raise HTTPException(503, "mfa_key_decryption_failed") from None
        count = match_counter(secret, code, after=factor.last_counter if factor.last_counter is not None else -1)
        if count is not None:
            factor.last_counter = count
            return device_id
    raise HTTPException(401, "invalid_mfa_code")


def _organizer_only(db: Session, account: WebAccount, session: WebSession):
    from demo_roles import role_for
    if role_for(db, account) != "organizer":
        raise HTTPException(403, "organizer_only_mfa_devices")
    require_privileged_mfa(db, account, session)


def _audit_device(db: Session, account_id: int, device_id: int | None, action: str):
    db.add(MFADeviceAudit(account_id=account_id, device_id=device_id, action=action,
                          created_at=datetime.now(timezone.utc)))


def _list_devices(db: Session, account_id: int):
    primary = db.get(MFAFactor, account_id)
    result = []
    if primary is not None and primary.enabled_at is not None:
        result.append({"id": "primary", "label": "Primary authenticator", "created_at": primary.created_at})
    result.extend({"id": str(f.id), "label": f.label, "created_at": f.created_at}
                  for f in _active_extra_devices(db, account_id))
    return result


def require_privileged_mfa(db: Session, account: WebAccount, session: WebSession) -> None:
    if not security_enabled():
        return
    from demo_roles import role_for
    if role_for(db,account) not in {"organizer","global_admin"}:
        from demo_organizer_teams import member_owners
        if not member_owners(db, account.id):
            return
    factor=db.get(MFAFactor,account.id)
    if factor is None or factor.enabled_at is None:
        raise HTTPException(403,"mfa_enrollment_required")
    assertion=db.get(MFASession,session.token_hash)
    if assertion is None or assertion.account_id != account.id or utc(assertion.verified_until) <= datetime.now(timezone.utc):
        raise HTTPException(403,"mfa_challenge_required")


def elevate(db: Session, account_id: int, session: WebSession) -> None:
    exp=min(utc(session.expires_at),datetime.now(timezone.utc)+timedelta(hours=ASSURANCE_HOURS))
    record=db.get(MFASession,session.token_hash)
    if record is None:
        db.add(MFASession(session_hash=session.token_hash,account_id=account_id,verified_until=exp))
    else:
        record.verified_until=exp


def install_mfa(app, get_db):
    @app.get("/demo/auth/mfa/status")
    def status(authorization: str | None = Header(default=None),db:Session=Depends(get_db)):
        account, session=session_for(db,authorization)
        factor=db.get(MFAFactor,account.id)
        assertion=db.get(MFASession,session.token_hash)
        from demo_organizer_teams import member_owners
        from demo_roles import role_for
        return {"organizer_devices_available": role_for(db, account) == "organizer",
                "enabled":bool(factor and factor.enabled_at),
                "elevated":bool(assertion and assertion.account_id==account.id and utc(assertion.verified_until)>datetime.now(timezone.utc)),
                "needs_setup":not bool(factor and factor.enabled_at),
                # This signed-in endpoint deliberately works before enrollment.
                # Team delegates must be able to see the MFA setup UI without
                # turning their actual account into a global organizer role.
                "team_access": bool(member_owners(db, account.id))}

    @app.post("/demo/auth/mfa/start")
    def start(payload: PasswordProof, authorization: str | None=Header(default=None),
              db:Session=Depends(get_db)):
        account,_=session_for(db,authorization)
        from demo_roles import role_for
        if role_for(db,account) not in {"organizer","global_admin"}:
            from demo_organizer_teams import member_owners
            if not member_owners(db, account.id):
                raise HTTPException(403,"privileged_account_required")
        guard_rate(db,"mfa_start",str(account.id),5,3600)
        record_rate(db,"mfa_start",str(account.id),3600)
        if not verify_password(payload.current_password,account.password_hash):
            raise HTTPException(403,"password_confirmation_failed")
        factor=db.get(MFAFactor,account.id)
        if factor is not None and factor.enabled_at is not None:
            raise HTTPException(409,"mfa_already_enabled")
        raw=secrets.token_bytes(20)
        encrypted=cipher().encrypt(raw)
        if factor is None:
            factor=MFAFactor(account_id=account.id, encrypted_secret=encrypted,
                              created_at=datetime.now(timezone.utc))
            db.add(factor)
        else:
            factor.encrypted_secret=encrypted
            factor.last_counter=None
        db.commit()
        base32=base64.b32encode(raw).decode().rstrip("=")
        name=quote(f"TicketTreat:{account.email}",safe="")
        issuer=quote("TicketTreat",safe="")
        return {"secret":base32,
                "otpauth_url":f"otpauth://totp/{name}?secret={base32}&issuer={issuer}&algorithm=SHA1&digits=6&period=30"}

    def verify(db: Session,authorization: str | None,code: str,should_enable: bool):
        account,session=session_for(db,authorization)
        guard_rate(db,"mfa_verify",str(account.id),10,900)
        record_rate(db,"mfa_verify",str(account.id),900)
        factor=db.query(MFAFactor).filter(MFAFactor.account_id==account.id).with_for_update().first()
        if factor is None or (should_enable and factor.enabled_at) or (not should_enable and not factor.enabled_at):
            raise HTTPException(409,"mfa_state_invalid")
        if should_enable:
            try:
                encoded=cipher().decrypt(factor.encrypted_secret)
            except InvalidToken:
                raise HTTPException(503,"mfa_key_decryption_failed") from None
            counter=match_counter(encoded,code,after=factor.last_counter if factor.last_counter is not None else -1)
            if counter is None:
                raise HTTPException(401,"invalid_mfa_code")
            factor.last_counter=counter
        else:
            _match_active_factor(db, factor, code)
        if should_enable:
            factor.enabled_at=datetime.now(timezone.utc)
        elevate(db,account.id,session)
        db.commit()
        return {"enabled":True,"elevated":True,"assurance_hours":ASSURANCE_HOURS}

    @app.post("/demo/auth/mfa/confirm")
    def confirm(payload:TOTPProof,authorization:str|None=Header(default=None),
                db:Session=Depends(get_db)):
        return verify(db,authorization,payload.code,True)

    @app.post("/demo/auth/mfa/elevate")
    def challenge(payload:TOTPProof,authorization:str|None=Header(default=None),
                  db:Session=Depends(get_db)):
        return verify(db,authorization,payload.code,False)

    @app.get("/demo/auth/mfa/devices")
    def list_devices(authorization: str | None = Header(default=None), db: Session = Depends(get_db)):
        account, session = session_for(db, authorization)
        _organizer_only(db, account, session)
        return {"devices": _list_devices(db, account.id), "maximum": MAX_ORGANIZER_FACTORS}

    @app.post("/demo/auth/mfa/devices/start")
    def start_extra(payload: ExtraDeviceStart, authorization: str | None = Header(default=None),
                    db: Session = Depends(get_db)):
        account, session = session_for(db, authorization)
        _organizer_only(db, account, session)
        guard_rate(db, "mfa_device_start", str(account.id), 5, 3600)
        record_rate(db, "mfa_device_start", str(account.id), 3600)
        if not verify_password(payload.current_password, account.password_hash):
            raise HTTPException(403, "password_confirmation_failed")
        label = payload.label.strip()
        if not label or any(ord(c) < 32 or ord(c) == 127 for c in label):
            raise HTTPException(422, "invalid_mfa_device_label")
        primary = (db.query(MFAFactor).filter(MFAFactor.account_id == account.id)
                   .with_for_update().first())
        if primary is None or primary.enabled_at is None:
            raise HTTPException(409, "mfa_enrollment_required")
        now = datetime.now(timezone.utc)
        devices = db.query(MFAExtraDevice).filter(MFAExtraDevice.account_id == account.id).with_for_update().all()
        for old in devices:
            if old.enabled_at is None and (
                old.enrollment_session_hash == session.token_hash or
                old.enrollment_expires_at is None or utc(old.enrollment_expires_at) < now
            ):
                # A canceled/abandoned setup must not consume a device slot.
                # Only the SAME elevated browser session can replace its live
                # enrollment; another session cannot invalidate it early.
                db.delete(old)
                _audit_device(db, account.id, old.id, "enrollment_replaced")
        remaining = [f for f in devices if f not in db.deleted]
        if len(remaining) + 1 >= MAX_ORGANIZER_FACTORS:
            raise HTTPException(409, "mfa_device_limit_reached")
        _match_active_factor(db, primary, payload.existing_code)
        raw = secrets.token_bytes(20)
        device = MFAExtraDevice(account_id=account.id, label=label,
                                encrypted_secret=cipher().encrypt(raw), created_at=now,
                                enrollment_session_hash=session.token_hash,
                                enrollment_expires_at=now + timedelta(minutes=DEVICE_ENROLL_MINUTES))
        db.add(device)
        db.flush()
        _audit_device(db, account.id, device.id, "enrollment_started")
        db.commit()
        base32 = base64.b32encode(raw).decode().rstrip("=")
        display = quote(f"TicketTreat:{account.email} ({label})", safe="")
        issuer = quote("TicketTreat", safe="")
        return {"device_id": device.id, "secret": base32,
                "otpauth_url": f"otpauth://totp/{display}?secret={base32}&issuer={issuer}&algorithm=SHA1&digits=6&period=30"}

    @app.post("/demo/auth/mfa/devices/confirm")
    def confirm_extra(payload: ExtraDeviceConfirm, authorization: str | None = Header(default=None),
                      db: Session = Depends(get_db)):
        account, session = session_for(db, authorization)
        _organizer_only(db, account, session)
        guard_rate(db, "mfa_device_confirm", str(account.id), 10, 900)
        record_rate(db, "mfa_device_confirm", str(account.id), 900)
        device = (db.query(MFAExtraDevice).filter(MFAExtraDevice.id == payload.device_id,
                  MFAExtraDevice.account_id == account.id).with_for_update().first())
        if device is None or device.enabled_at is not None or device.enrollment_session_hash != session.token_hash \
                or device.enrollment_expires_at is None or utc(device.enrollment_expires_at) <= datetime.now(timezone.utc):
            raise HTTPException(409, "mfa_device_enrollment_expired")
        try:
            secret = cipher().decrypt(device.encrypted_secret)
        except InvalidToken:
            raise HTTPException(503, "mfa_key_decryption_failed") from None
        counter = match_counter(secret, payload.code)
        if counter is None:
            raise HTTPException(401, "invalid_mfa_code")
        device.last_counter = counter
        device.enabled_at = datetime.now(timezone.utc)
        device.enrollment_session_hash = None
        device.enrollment_expires_at = None
        _audit_device(db, account.id, device.id, "enrolled")
        # A newly enrolled device must not inherit an earlier MFA assertion.
        db.query(MFASession).filter(MFASession.account_id == account.id).delete(synchronize_session=False)
        db.commit()
        return {"devices": _list_devices(db, account.id), "maximum": MAX_ORGANIZER_FACTORS}

    @app.post("/demo/auth/mfa/devices/remove")
    def remove_device(payload: ExtraDeviceRemove, authorization: str | None = Header(default=None),
                      db: Session = Depends(get_db)):
        account, session = session_for(db, authorization)
        _organizer_only(db, account, session)
        guard_rate(db, "mfa_device_remove", str(account.id), 5, 3600)
        record_rate(db, "mfa_device_remove", str(account.id), 3600)
        if not verify_password(payload.current_password, account.password_hash):
            raise HTTPException(403, "password_confirmation_failed")
        primary = (db.query(MFAFactor).filter(MFAFactor.account_id == account.id)
                   .with_for_update().first())
        if primary is None or primary.enabled_at is None:
            raise HTTPException(409, "mfa_enrollment_required")
        extras = _active_extra_devices(db, account.id, lock=True)
        target = next((f for f in extras if str(f.id) == payload.device), None)
        if payload.device != "primary" and target is None:
            raise HTTPException(404, "mfa_device_not_found")
        if not extras:
            raise HTTPException(409, "mfa_cannot_remove_last_device")
        # A device cannot authorise its own removal; require a DIFFERENT device.
        _match_active_factor(db, primary, payload.other_device_code, exclude=payload.device)
        if payload.device == "primary":
            promoted = extras[0]
            primary.encrypted_secret = promoted.encrypted_secret
            primary.last_counter = promoted.last_counter
            primary.enabled_at = promoted.enabled_at
            primary.created_at = promoted.created_at
            db.delete(promoted)
            audit_id = None
        else:
            db.delete(target)
            audit_id = target.id
        _audit_device(db, account.id, audit_id, "removed")
        db.query(MFASession).filter(MFASession.account_id == account.id).delete(synchronize_session=False)
        db.commit()
        return {"devices": _list_devices(db, account.id), "maximum": MAX_ORGANIZER_FACTORS}
