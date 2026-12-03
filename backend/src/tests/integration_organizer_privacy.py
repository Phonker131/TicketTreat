"""Production-mode tests for controlled organizer admission and account erasure."""
import base64,os,secrets,time,unittest
from datetime import timedelta
from unittest.mock import patch
from fastapi.testclient import TestClient
if not os.getenv("DATABASE_URL","").endswith("/tickettreat_ci"):
    raise RuntimeError("Requires disposable CI database")
import main
from db.session import SessionLocal
from demo_accounts import WebAccount,WebSession,token_hash
from demo_auth_security import hash_password
from demo_account_recovery import VerifiedEmail,now
from demo_mfa import _code
from demo_privacy import PrivacyRequest
from demo_roles import OrganizerApplication,WebAccountRole


class ApprovalAndPrivacyTests(unittest.TestCase):
    def verified_signup(self, client, payload):
        email = payload["email"]
        with patch("demo_email.configured", return_value=True), \
             patch("demo_quick_signup.send_code"), \
             patch("demo_quick_signup.secrets.randbelow", return_value=12345678):
            requested = client.post("/demo/auth/quick/request", json={
                "email": email, "first_name": payload["first_name"],
                "privacy_accepted": True, "privacy_version": "2026-10",
            })
        self.assertEqual(requested.status_code, 200, requested.text)
        return client.post("/demo/auth/signup", json={**payload, "email_code": "12345678"})

    def test_admin_mfa_organizer_approval_and_eligible_privacy_erasure(self):
        previous=os.environ.get("GLOBAL_ADMIN_ACCOUNT_IDS")
        admin_pwd="privileged-test-password-123"
        user_pwd="participant-test-password-123"
        with SessionLocal() as db:
            g=main.DemoGuest(access_token=secrets.token_urlsafe(32),
                first_name="Super",email=f"super-{secrets.token_hex(8)}@example.invalid")
            db.add(g);db.flush()
            a=WebAccount(email=g.email,first_name="Super",last_name="Operator",
                password_hash=hash_password(admin_pwd),guest_id=g.id,contact_preference="email")
            db.add(a);db.flush()
            admin_id=a.id
            db.add(VerifiedEmail(account_id=a.id,verified_at=now()))
            session=secrets.token_urlsafe(36)
            db.add(WebSession(account_id=a.id,token_hash=token_hash(session),
                expires_at=now()+timedelta(days=2)))
            db.commit()
        os.environ["GLOBAL_ADMIN_ACCOUNT_IDS"]=str(admin_id)
        try:
            with TestClient(main.app) as client:
                admin={"Authorization":"Bearer "+session}
                pre=client.get("/demo/manage/organizer-applications",headers=admin)
                self.assertEqual(pre.status_code,403,pre.text)
                step=client.post("/demo/auth/mfa/start",headers=admin,
                    json={"current_password":admin_pwd})
                self.assertEqual(step.status_code,200,step.text)
                encoded=step.json()["secret"]
                secret=base64.b32decode(encoded+"="*((8-len(encoded)%8)%8))
                code=_code(secret,int(time.time())//30)
                elevated=client.post("/demo/auth/mfa/confirm",headers=admin,json={"code":code})
                self.assertEqual(elevated.status_code,200,elevated.text)
                unique=f"applicant-{secrets.token_hex(9)}@example.invalid"
                application=self.verified_signup(client,{
                    "email":unique,"password":user_pwd,
                    "first_name":"Future","last_name":"Organizer",
                    "account_role":"organizer","country_code":"CZ","city":"Prague",
                })
                self.assertEqual(application.status_code,201,application.text)
                self.assertEqual(application.json()["profile"]["account"]["role"],"participant")
                app_id=application.json()["profile"]["account"]["id"]
                applicant={"Authorization":"Bearer "+application.json()["token"]}
                state=client.get("/demo/auth/organizer-application",headers=applicant)
                self.assertEqual(state.json()["status"],"none")
                incomplete=client.post("/demo/auth/organizer-application",headers=applicant)
                self.assertEqual(incomplete.status_code,422,incomplete.text)
                data={"project_name":"Test concert project","organizer_type":"artist","description":"We plan to organize local concerts.","city":"Praha","ticket_type":"both","truthful":True,"language":"en"}
                submitted=client.post("/demo/auth/organizer-application",headers=applicant,json=data)
                self.assertEqual(submitted.status_code,202,submitted.text)
                state=client.get("/demo/auth/organizer-application",headers=applicant)
                self.assertEqual(state.json()["status"],"pending")
                self.assertFalse(state.json()["legacy"])
                self.assertEqual(state.json()["details"]["project_name"],data["project_name"])
                denied=client.post(f"/demo/manage/organizer-applications/{app_id}/request-information",
                    headers=applicant,json={"fields":["description"]})
                self.assertEqual(denied.status_code,403,denied.text)
                requested=client.post(f"/demo/manage/organizer-applications/{app_id}/request-information",
                    headers=admin,json={"fields":["description"]})
                self.assertEqual(requested.status_code,200,requested.text)
                state=client.get("/demo/auth/organizer-application",headers=applicant).json()
                self.assertEqual(state["status"],"needs_info")
                self.assertEqual(state["requested_fields"],["description"])
                premature=client.post(f"/demo/manage/organizer-applications/{app_id}/decision",
                    headers=admin,json={"approve":True,"format_category":"community","reason":"Community format reviewed","revision":state["revision"],"language":"en"})
                self.assertEqual(premature.status_code,404,premature.text)
                submitted=client.post("/demo/auth/organizer-application",headers=applicant,
                    json={**data,"description":"We plan to organize small social workshops in Prague."})
                self.assertEqual(submitted.status_code,202,submitted.text)
                self.assertTrue(application.json()["profile"]["email_verified"])
                pending=client.get("/demo/manage/organizer-applications",headers=admin)
                self.assertEqual(pending.status_code,200,pending.text)
                self.assertIn(app_id,[x["account_id"] for x in pending.json()])
                current=next(x for x in pending.json() if x["account_id"]==app_id)
                stale=client.post(f"/demo/manage/organizer-applications/{app_id}/decision",
                    headers=admin,json={"approve":True,"format_category":"community","reason":"Community format reviewed","revision":"1","language":"en"})
                self.assertEqual(stale.status_code,409,stale.text)
                reason="The submitted event is outside our current format policy."
                rejected=client.post(f"/demo/manage/organizer-applications/{app_id}/decision",
                    headers=admin,json={"approve":False,"format_category":"excluded","reason_code":"format","reason":reason,"revision":current["revision"],"language":"en"})
                self.assertEqual(rejected.status_code,200,rejected.text)
                rejected_state=client.get("/demo/auth/organizer-application",headers=applicant).json()
                self.assertEqual(rejected_state["role"],"participant")
                self.assertEqual(rejected_state["decision"]["reason"],reason)
                self.assertEqual(rejected_state["decision"]["reason_code"],"format")
                self.assertNotIn("reviewer_id",rejected_state["decision"])
                retry=client.post("/demo/auth/organizer-application",headers=applicant,
                    json={**data,"description":"We plan to organize small social workshops in Prague."})
                self.assertEqual(retry.status_code,429,retry.text)
                fresh=client.post("/demo/auth/organizer-application",headers=applicant,
                    json={**data,"description":"We plan to organize a board game community evening in Prague."})
                self.assertEqual(fresh.status_code,202,fresh.text)
                current=client.get("/demo/auth/organizer-application",headers=applicant).json()
                self.assertIsNone(current["decision"])
                self.assertEqual(current["status"],"pending")
                approved=client.post(f"/demo/manage/organizer-applications/{app_id}/decision",
                    headers=admin,json={"approve":True,"format_category":"borderline","reason":"Independent themed event with accompanying music","revision":current["revision"],"language":"en"})
                self.assertEqual(approved.status_code,200,approved.text)
                self.assertEqual(approved.json()["status"],"approved")
                privileged=client.get("/demo/manage/me",headers=applicant)
                self.assertEqual(privileged.status_code,403,privileged.text)
                self.assertEqual(privileged.json()["detail"],"mfa_enrollment_required")
                # An existing verified account may be explicitly delegated
                # global-admin privileges by another MFA-verified admin.
                granted=client.post("/demo/manage/global-admins/grant",headers=admin,
                    json={"email":unique})
                self.assertEqual(granted.status_code,200,granted.text)
                self.assertEqual(granted.json()["role"],"global_admin")
                from demo_roles import role_for
                with SessionLocal() as db:
                    target=db.get(WebAccount,app_id)
                    self.assertEqual(role_for(db,target),"global_admin")
                delegated=client.get("/demo/manage/me",headers=applicant)
                self.assertEqual(delegated.status_code,403,delegated.text)
                self.assertEqual(delegated.json()["detail"],"mfa_enrollment_required")
                taken=client.delete(f"/demo/manage/global-admins/{app_id}",headers=admin)
                self.assertEqual(taken.status_code,200,taken.text)
                with SessionLocal() as db:
                    self.assertEqual(role_for(db,db.get(WebAccount,app_id)),"organizer")

                # A ticket-free participant can request and receive an
                # audited erasure after manual approval, without affecting
                # other users or the legacy bookings tables.
                unique2=f"erase-{secrets.token_hex(9)}@example.invalid"
                signup=self.verified_signup(client,{
                    "email":unique2,"password":user_pwd,
                    "first_name":"Delete","last_name":"Me",
                    "country_code":"CZ","city":"Prague",
                })
                self.assertEqual(signup.status_code,201,signup.text)
                user_headers={"Authorization":"Bearer "+signup.json()["token"]}
                # A legacy pending application remains untouched and cannot receive new clarification requests.
                legacy_id=signup.json()["profile"]["account"]["id"]
                with SessionLocal() as db:
                    db.add(OrganizerApplication(account_id=legacy_id,status="pending"))
                    db.commit()
                legacy=client.get("/demo/auth/organizer-application",headers=user_headers).json()
                self.assertTrue(legacy["legacy"])
                self.assertIsNone(legacy["details"])
                legacy_request=client.post(f"/demo/manage/organizer-applications/{legacy_id}/request-information",
                    headers=admin,json={"fields":["description"]})
                self.assertEqual(legacy_request.status_code,409,legacy_request.text)
                req=client.post("/demo/auth/privacy-request",headers=user_headers,
                    json={"current_password":user_pwd})
                self.assertEqual(req.status_code,202,req.text)
                from demo_privacy import PrivacyRequest
                with SessionLocal() as db:
                    account=db.query(WebAccount).filter(WebAccount.email==unique2).first()
                    pending_id=db.query(PrivacyRequest.id).filter(
                        PrivacyRequest.account_id==account.id).first()[0]
                fulfilled=client.post(f"/demo/manage/privacy-requests/{pending_id}/fulfill",
                    headers=admin,json={"confirmation":"ERASE",
                        "justification":"Verified approved data-subject erasure test"})
                self.assertEqual(fulfilled.status_code,200,fulfilled.text)
                self.assertEqual(fulfilled.json()["status"],"fulfilled")
                revoked=client.get("/demo/auth/me",headers=user_headers)
                self.assertEqual(revoked.status_code,401,revoked.text)
                with SessionLocal() as db:
                    self.assertIsNone(db.query(WebAccount).filter(WebAccount.email==unique2).first())
                    self.assertEqual(db.get(PrivacyRequest,pending_id).status,"fulfilled")
        finally:
            if previous is None:os.environ.pop("GLOBAL_ADMIN_ACCOUNT_IDS",None)
            else:os.environ["GLOBAL_ADMIN_ACCOUNT_IDS"]=previous


if __name__=="__main__":
    unittest.main()
