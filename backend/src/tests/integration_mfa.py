"""MFA end-to-end API smoke checks on isolated PostgreSQL."""
import base64
import os
import secrets
import time
import unittest
from datetime import timedelta
from unittest.mock import patch

from fastapi.testclient import TestClient
if not os.getenv("DATABASE_URL", "").endswith("/tickettreat_ci"):
    raise RuntimeError("Unsafe test database")

import main
from db.session import SessionLocal
from demo_accounts import WebAccount,WebSession,token_hash
from demo_roles import WebAccountRole
from demo_account_recovery import VerifiedEmail, now
from demo_auth_security import hash_password
from demo_mfa import _code


class PrivilegedMFATests(unittest.TestCase):
    def test_organizer_session_requires_real_second_factor(self):
        secret_password="mfa-unit-password-123456"
        with SessionLocal() as db:
            guest=main.DemoGuest(access_token=secrets.token_urlsafe(32),
                first_name="MFA",last_name="User",email=f"mfa-{secrets.token_hex(10)}@example.invalid")
            db.add(guest); db.flush()
            account=WebAccount(email=guest.email,first_name="MFA",last_name="User",
                guest_id=guest.id, password_hash=hash_password(secret_password),
                contact_preference="email")
            db.add(account);db.flush()
            db.add(WebAccountRole(account_id=account.id,role="organizer"))
            db.add(VerifiedEmail(account_id=account.id,verified_at=now()))
            bearer=secrets.token_urlsafe(36)
            db.add(WebSession(account_id=account.id,token_hash=token_hash(bearer),
                              expires_at=now()+timedelta(days=2)))
            db.commit()

        headers={"Authorization":"Bearer "+bearer}
        with TestClient(main.app) as client:
            blocked=client.get("/demo/manage/me",headers=headers)
            self.assertEqual(blocked.status_code,403,blocked.text)
            self.assertEqual(blocked.json()["detail"],"mfa_enrollment_required")
            enrollment=client.post("/demo/auth/mfa/start",json={"current_password":secret_password},
                                   headers=headers)
            self.assertEqual(enrollment.status_code,200,enrollment.text)
            raw=enrollment.json()["secret"]
            key=base64.b32decode(raw+"="*((8-len(raw)%8)%8))
            first_code=_code(key,int(time.time())//30)
            enabled=client.post("/demo/auth/mfa/confirm",headers=headers,json={"code":first_code})
            self.assertEqual(enabled.status_code,200,enabled.text)
            self.assertTrue(enabled.json()["elevated"])
            management=client.get("/demo/manage/me",headers=headers)
            self.assertEqual(management.status_code,200,management.text)
            from demo_mfa import MFASession
            with SessionLocal() as db:
                elevation=db.get(MFASession,token_hash(bearer))
                db.delete(elevation)
                db.commit()
            challenge=client.get("/demo/manage/me",headers=headers)
            self.assertEqual(challenge.status_code,403,challenge.text)
            self.assertEqual(challenge.json()["detail"],"mfa_challenge_required")
            # The immediately reused TOTP is intentionally rejected to
            # stop MFA replay; users provide the next 30-second code.
            replay=client.post("/demo/auth/mfa/elevate",headers=headers,json={"code":first_code})
            self.assertEqual(replay.status_code,401,replay.text)

    def test_second_factor_is_independent_and_primary_can_be_revoked(self):
        from demo_mfa import MFAFactor,MFAExtraDevice,MFASession,cipher
        password="organizer-second-device-password"
        first_secret=secrets.token_bytes(20)
        with SessionLocal() as db:
            guest=main.DemoGuest(access_token=secrets.token_urlsafe(32),first_name="Multi",
                                 last_name="Factor",email=f"mfa-extra-{secrets.token_hex(10)}@example.invalid")
            db.add(guest);db.flush()
            account=WebAccount(email=guest.email,first_name="Multi",last_name="Factor",
                               guest_id=guest.id,password_hash=hash_password(password),contact_preference="email")
            db.add(account);db.flush()
            db.add(WebAccountRole(account_id=account.id,role="organizer"))
            db.add(VerifiedEmail(account_id=account.id,verified_at=now()))
            bearer=secrets.token_urlsafe(36);hashed=token_hash(bearer)
            db.add(WebSession(account_id=account.id,token_hash=hashed,
                              expires_at=now()+timedelta(days=2)))
            db.add(MFAFactor(account_id=account.id,encrypted_secret=cipher().encrypt(first_secret),
                             created_at=now(),enabled_at=now()))
            db.add(MFASession(session_hash=hashed,account_id=account.id,
                              verified_until=now()+timedelta(hours=8)))
            account_id=account.id;db.commit()
        headers={"Authorization":"Bearer "+bearer}
        tick=int(time.time())
        with TestClient(main.app) as client:
            denied=client.post("/demo/auth/mfa/devices/start",headers=headers,json={
                "label":"Colleague phone","current_password":"bad-password",
                "existing_code":_code(first_secret,tick//30)})
            self.assertEqual(denied.status_code,403,denied.text)
            started=client.post("/demo/auth/mfa/devices/start",headers=headers,json={
                "label":"Colleague phone","current_password":password,
                "existing_code":_code(first_secret,tick//30)})
            self.assertEqual(started.status_code,200,started.text)
            device_id=started.json()["device_id"]
            # Canceling an unfinished UI flow and restarting in the same
            # verified session must not consume a device slot for ten minutes.
            with patch("demo_mfa.time.time",return_value=tick+30):
                restarted=client.post("/demo/auth/mfa/devices/start",headers=headers,json={
                    "label":"Replacement phone","current_password":password,
                    "existing_code":_code(first_secret,(tick+30)//30)})
            self.assertEqual(restarted.status_code,200,restarted.text)
            self.assertNotEqual(restarted.json()["device_id"],device_id)
            stale=client.post("/demo/auth/mfa/devices/confirm",headers=headers,json={
                "device_id":device_id,"code":"000000"})
            self.assertEqual(stale.status_code,409,stale.text)
            device_id=restarted.json()["device_id"]
            started=restarted
            encoded=started.json()["secret"]
            second_secret=base64.b32decode(encoded+"="*((8-len(encoded)%8)%8))
            self.assertNotEqual(first_secret,second_secret)
            self.assertEqual(len(client.get("/demo/auth/mfa/devices",headers=headers).json()["devices"]),1)
            confirmed=client.post("/demo/auth/mfa/devices/confirm",headers=headers,json={
                "device_id":device_id,"code":_code(second_secret,tick//30)})
            self.assertEqual(confirmed.status_code,200,confirmed.text)
            self.assertEqual(len(confirmed.json()["devices"]),2)
            self.assertFalse(client.get("/demo/auth/mfa/status",headers=headers).json()["elevated"])
            with patch("demo_mfa.time.time",return_value=tick+60):
                code=_code(second_secret,(tick+60)//30)
                elevated=client.post("/demo/auth/mfa/elevate",headers=headers,json={"code":code})
                self.assertEqual(elevated.status_code,200,elevated.text)
                replay=client.post("/demo/auth/mfa/elevate",headers=headers,json={"code":code})
                self.assertEqual(replay.status_code,401,replay.text)
            with patch("demo_mfa.time.time",return_value=tick+120):
                removed=client.post("/demo/auth/mfa/devices/remove",headers=headers,json={
                    "device":"primary","current_password":password,
                    "other_device_code":_code(second_secret,(tick+120)//30)})
                self.assertEqual(removed.status_code,200,removed.text)
                self.assertEqual([row["id"] for row in removed.json()["devices"]],["primary"])
            with SessionLocal() as db:
                self.assertEqual(db.query(MFAExtraDevice).filter_by(account_id=account_id).count(),0)
                self.assertEqual(cipher().decrypt(db.get(MFAFactor,account_id).encrypted_secret),second_secret)
                self.assertIsNone(db.get(MFASession,hashed))


if __name__=="__main__":
    unittest.main()
