"""Free-pilot scoped staffing, settings and admission regressions.

Runs only on the isolated CI PostgreSQL database; never accesses Railway.
"""
import base64
import os
import secrets
import time
import unittest
from unittest.mock import patch
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from fastapi.testclient import TestClient

if not os.getenv("DATABASE_URL", "").endswith("/tickettreat_ci"):
    raise RuntimeError("Disposable CI database required")

import main
from db.session import SessionLocal
from demo_accounts import WebAccount, WebSession, token_hash
from demo_roles import WebAccountRole, EventOwnership
from demo_account_recovery import VerifiedEmail, now
from demo_auth_security import hash_password
from demo_mfa import _code
from demo_email import EmailOutbox,render_email
from demo_pilot_ops import staff_notification_context
from demo_telegram_notifications import TelegramNotificationOutbox,render_message
from demo_telegram import DemoTelegramIdentity
from demo_ticket_codes import printed_ticket_code


def account_with_session(db, role="participant"):
    email=f"pilot-{secrets.token_hex(12)}@example.invalid"
    pw="pilot-safe-password-2026"
    guest=main.DemoGuest(access_token=secrets.token_urlsafe(32),
                         first_name="Pilot",last_name="User",email=email)
    db.add(guest);db.flush()
    user=WebAccount(email=email,first_name="Pilot",last_name="User",
                    guest_id=guest.id,password_hash=hash_password(pw),
                    contact_preference="email")
    db.add(user);db.flush()
    db.add(VerifiedEmail(account_id=user.id,verified_at=now()))
    db.add(WebAccountRole(account_id=user.id,role=role))
    token=secrets.token_urlsafe(36)
    db.add(WebSession(account_id=user.id,token_hash=token_hash(token),
                      expires_at=now()+timedelta(days=3)))
    return user,guest,pw,{"Authorization":"Bearer "+token}


class PilotScopedOperationsTests(unittest.TestCase):
    def test_checkin_grant_metrics_cutoff_and_revocation(self):
        with SessionLocal() as db:
            event=main.Event(title="Pilot staff scoped checkin",price=Decimal("0"),
                starts_at=datetime.now(timezone.utc).replace(tzinfo=None)+timedelta(days=2),
                max_participants=5,currency="CZK",description="CI pilot event",location="Prague")
            db.add(event);db.flush()
            organizer,_,password,owner_headers=account_with_session(db,"organizer")
            worker,worker_guest,_,worker_headers=account_with_session(db)
            attendee,guest,_,attendee_headers=account_with_session(db)
            db.add(EventOwnership(event_id=event.id,owner_account_id=organizer.id))
            db.add(DemoTelegramIdentity(telegram_id=771000000000+worker.id,guest_id=worker_guest.id))
            ticket=main.DemoTicket(event_id=event.id,guest_id=guest.id,
                    qr_token=secrets.token_urlsafe(32),ticket_status="active",
                    payment_status="not_required",payment_provider="free",
                    payment_amount="0",currency="CZK")
            db.add(ticket);db.commit()
            event_id=event.id
            qr=ticket.qr_token
            worker_id=worker.id
            ticket_id=ticket.id

        with TestClient(main.app) as client:
            owner=client.get(f"/demo/manage/events/{event_id}/insights",headers=owner_headers)
            self.assertEqual(owner.status_code,403)
            enroll=client.post("/demo/auth/mfa/start",headers=owner_headers,
                json={"current_password":password})
            self.assertEqual(enroll.status_code,200,enroll.text)
            raw=enroll.json()["secret"]
            secret=base64.b32decode(raw+"="*((8-len(raw)%8)%8))
            enabled=client.post("/demo/auth/mfa/confirm",headers=owner_headers,
                json={"code":_code(secret,int(time.time())//30)})
            self.assertEqual(enabled.status_code,200,enabled.text)
            report=client.get(f"/demo/manage/events/{event_id}/insights",headers=owner_headers)
            self.assertEqual(report.status_code,200,report.text)
            self.assertEqual(report.json()["active_qr_tickets"],1)
            self.assertEqual(report.json()["checked_in"],0)
            settings=client.put(f"/demo/manage/events/{event_id}/pilot-settings",
                headers=owner_headers,json={"signup_cutoff_minutes":10080,
                                            "reminder_minutes":[10080,1440,180]})
            self.assertEqual(settings.status_code,200,settings.text)
            booking=client.post(f"/demo/me/events/{event_id}/checkout",
                headers=attendee_headers,json={"language":"en"})
            self.assertEqual(booking.status_code,409,booking.text)
            self.assertEqual(booking.json()["detail"],"event_registration_closed")
            # Demo API isolates legacy bot routes (403). Test the same
            # server-side registration handler without weakening that boundary.
            legacy=client.post(f"/events/{event_id}/register",
                json={"telegram_id":12345678901234})
            self.assertEqual(legacy.status_code,403,legacy.text)
            with SessionLocal() as db:
                handler_result=main.register_to_event(
                    event_id,main.EventRegistrationCreate(telegram_id=12345678901234),db=db)
            self.assertEqual(handler_result["error"],"event_registration_closed")
            bad=client.put(f"/demo/manage/events/{event_id}/pilot-settings",
                headers=owner_headers,json={"signup_cutoff_minutes":0,
                                            "reminder_minutes":[1440,1440]})
            self.assertEqual(bad.status_code,422,bad.text)
            denied=client.post("/demo/pilot/check-in",headers=worker_headers,
                               json={"qr_token":qr})
            self.assertEqual(denied.status_code,403,denied.text)
            # Printed codes must not bypass the event-scoped access check.
            denied_printed=client.post("/demo/pilot/check-in",headers=worker_headers,
                json={"qr_token":f"CRD{ticket_id:06d}"})
            self.assertEqual(denied_printed.status_code,403,denied_printed.text)
            self.assertEqual(client.get("/demo/pilot/check-in-access",
                headers=worker_headers).json()["events"],[])
            with patch("demo_email.configured",return_value=True), \
                 patch("demo_telegram_notifications.configured",return_value=True):
                granted=client.post(f"/demo/manage/events/{event_id}/checkin-staff",
                    headers=owner_headers,json={"email":worker.email})
            self.assertEqual(granted.status_code,201,granted.text)
            self.assertEqual(set(granted.json()["queued_channels"]),{"email","telegram"})
            roster=client.get("/demo/pilot/check-in-access",headers=worker_headers)
            self.assertEqual(roster.status_code,200,roster.text)
            self.assertEqual([row["id"] for row in roster.json()["events"]],[event_id])
            self.assertFalse(roster.json()["can_scan_all"])
            self.assertNotIn("guest",str(roster.json()))
            with SessionLocal() as db:
                mail=db.query(EmailOutbox).filter(EmailOutbox.kind=="checkin_staff",
                    EmailOutbox.recipient==worker.email).order_by(EmailOutbox.id.desc()).first()
                telegram=db.query(TelegramNotificationOutbox).filter(
                    TelegramNotificationOutbox.kind=="checkin_staff",
                    TelegramNotificationOutbox.event_id==event_id).first()
                self.assertIsNotNone(mail)
                self.assertIsNotNone(telegram)
                self.assertIsNotNone(staff_notification_context(db,mail.event_key))
                with patch.dict(os.environ,{"EMAIL_FROM":"TicketTreat <support@tickettreat.eu>"}):
                    payload=render_email(mail,db)
                self.assertIn(f"/admin/check-in?event={event_id}",payload["text"])
                self.assertNotIn("qr_token",payload["text"])
                text, keyboard=render_message(telegram,db.get(main.Event,event_id),None)
                self.assertIn("check-in access",text)
                self.assertEqual(keyboard["inline_keyboard"][0][0]["url"],
                                 f"https://tickettreat.eu/admin/check-in?event={event_id}")
            with patch("demo_email.configured",return_value=True), \
                 patch("demo_telegram_notifications.configured",return_value=True):
                reminder=client.post(
                    f"/demo/manage/events/{event_id}/checkin-staff/{worker_id}/notify",
                    headers=owner_headers)
            self.assertEqual(reminder.status_code,200,reminder.text)
            self.assertEqual(set(reminder.json()["queued_channels"]),{"email","telegram"})
            self.assertEqual(client.post(
                f"/demo/manage/events/{event_id}/checkin-staff/{worker_id}/notify",
                headers=worker_headers).status_code,403)
            forbidden=client.get(f"/demo/manage/events/{event_id}/participants",
                                 headers=worker_headers)
            self.assertEqual(forbidden.status_code,403,forbidden.text)
            # Even a valid, guessable printed ticket ID in a different event
            # must look identical to a nonexistent ticket to this staff member.
            # This also ensures foreign QR tokens cannot trigger admission.
            with SessionLocal() as db:
                foreign_event=main.Event(title="Other organizer's event",price=Decimal("0"),
                    starts_at=datetime.now(timezone.utc).replace(tzinfo=None)+timedelta(days=3),
                    max_participants=10,currency="CZK",description="Authorization test",location="Prague")
                db.add(foreign_event);db.flush()
                foreign_ticket=main.DemoTicket(event_id=foreign_event.id,
                    guest_id=db.get(main.DemoTicket,ticket_id).guest_id,
                    qr_token=secrets.token_urlsafe(32),ticket_status="active",
                    payment_status="not_required",payment_provider="free",
                    payment_amount="0",currency="CZK")
                db.add(foreign_ticket);db.flush()
                foreign_id,foreign_qr=foreign_ticket.id,foreign_ticket.qr_token
                db.commit()
            for candidate in (printed_ticket_code(foreign_qr),foreign_qr,
                              printed_ticket_code(secrets.token_urlsafe(32))):
                hidden=client.post("/demo/pilot/check-in",headers=worker_headers,
                    json={"qr_token":candidate,"event_id":event_id})
                self.assertEqual(hidden.status_code,404,hidden.text)
                self.assertEqual(hidden.json()["detail"],"ticket_not_found")
            # Old sequential ticket IDs are invalid even when an authorized
            # staff member knows the real ticket ID.
            guessed=client.post("/demo/pilot/check-in",headers=worker_headers,
                json={"qr_token":f"CRD{foreign_id:06d}","event_id":event_id})
            self.assertEqual(guessed.status_code,400,guessed.text)
            self.assertEqual(guessed.json()["detail"],"invalid_qr_token")
            with SessionLocal() as db:
                self.assertIsNone(db.get(main.DemoTicket,foreign_id).checked_in_at)
            wrong=client.post("/demo/pilot/check-in",headers=worker_headers,
                json={"qr_token":qr,"event_id":event_id+10000})
            self.assertEqual(wrong.status_code,409,wrong.text)
            self.assertEqual(wrong.json()["detail"],"ticket_wrong_event")
            with SessionLocal() as db:
                self.assertIsNone(db.get(main.DemoTicket,ticket_id).checked_in_at)
            admitted=client.post("/demo/pilot/check-in",headers=worker_headers,
                                 json={"qr_token":qr,"event_id":event_id})
            self.assertEqual(admitted.status_code,200,admitted.text)
            self.assertEqual(admitted.json()["status"],"checked_in")
            self.assertNotIn("qr_token",admitted.json()["ticket"])
            self.assertNotIn("access_token",admitted.json()["ticket"]["guest"])
            duplicate=client.post("/demo/pilot/check-in",headers=worker_headers,
                                  json={"qr_token":qr})
            self.assertEqual(duplicate.status_code,200,duplicate.text)
            self.assertEqual(duplicate.json()["status"],"already_checked_in")
            # Random printable ticket codes can be entered without the hyphen.
            # Manual and QR paths share the same checked-in state.
            printed_duplicate=client.post("/demo/pilot/check-in",headers=worker_headers,
                json={"qr_token":printed_ticket_code(qr).replace("-", "")})
            self.assertEqual(printed_duplicate.status_code,200,printed_duplicate.text)
            self.assertEqual(printed_duplicate.json()["status"],"already_checked_in")
            self.assertNotIn("qr_token",printed_duplicate.json()["ticket"])
            forbidden_manual=client.post(
                f"/demo/manage/events/{event_id}/check-in-by-list/{ticket_id}",
                headers=worker_headers)
            self.assertEqual(forbidden_manual.status_code,403,forbidden_manual.text)
            manual=client.post(
                f"/demo/manage/events/{event_id}/check-in-by-list/{ticket_id}",
                headers=owner_headers)
            self.assertEqual(manual.status_code,200,manual.text)
            self.assertEqual(manual.json()["status"],"already_checked_in")
            history=client.get("/demo/me/attendance",headers=attendee_headers)
            self.assertEqual(history.status_code,200,history.text)
            self.assertEqual(history.json()["visit_count"],1)
            updated=client.get(f"/demo/manage/events/{event_id}/insights",headers=owner_headers)
            self.assertEqual(updated.json()["checked_in"],1)
            # A fourth scan must work after three successful admissions and
            # manual opaque ticket-code entry must work without the QR secret.
            with SessionLocal() as db:
                extra=[]
                for n in range(4):
                    extra_guest=main.DemoGuest(access_token=secrets.token_urlsafe(32),
                        first_name="Repeat",last_name="Guest",
                        email=f"scan-{secrets.token_hex(12)}@example.invalid")
                    db.add(extra_guest);db.flush()
                    new_ticket=main.DemoTicket(event_id=event_id,guest_id=extra_guest.id,
                        qr_token=secrets.token_urlsafe(32),ticket_status="active",
                        payment_status="not_required",payment_provider="free",
                        payment_amount="0",currency="CZK")
                    db.add(new_ticket);db.flush()
                    extra.append((new_ticket.id,new_ticket.qr_token,main.ticket_code(new_ticket)))
                db.commit()
            for ticket_number, token_value, _ in extra[:3]:
                checked=client.post("/demo/pilot/check-in",headers=worker_headers,
                    json={"qr_token":f"TICKETTREAT:TICKET:{token_value}"})
                self.assertEqual(checked.status_code,200,checked.text)
                self.assertEqual(checked.json()["status"],"checked_in")
            fourth_id=extra[3][0]
            # The former sequential printed code is no longer a credential.
            self.assertEqual(client.post("/demo/pilot/check-in", headers=worker_headers,
                json={"qr_token": f"CRD{fourth_id:06d}"}).status_code, 400)
            fourth=client.post("/demo/pilot/check-in",headers=worker_headers,
                json={"qr_token":extra[3][2]})
            self.assertEqual(fourth.status_code,200,fourth.text)
            self.assertEqual(fourth.json()["status"],"checked_in")
            self.assertNotIn("qr_token",fourth.json()["ticket"])
            revoked=client.delete(
                f"/demo/manage/events/{event_id}/checkin-staff/{worker_id}",
                headers=owner_headers)
            self.assertEqual(revoked.status_code,200,revoked.text)
            rejected=client.post("/demo/pilot/check-in",headers=worker_headers,
                                 json={"qr_token":qr})
            self.assertEqual(rejected.status_code,403,rejected.text)
            self.assertEqual(client.get("/demo/pilot/check-in-access",
                headers=worker_headers).json()["events"],[])
            with SessionLocal() as db:
                self.assertIsNone(staff_notification_context(db,mail.event_key))
                self.assertIsNone(staff_notification_context(db,telegram.event_key))
                with patch.dict(os.environ,{"EMAIL_FROM":"TicketTreat <support@tickettreat.eu>"}):
                    self.assertIsNone(render_email(mail,db))


if __name__ == "__main__":
    unittest.main()
