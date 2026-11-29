"""One-shot, reversible-by-data-review test seller fixture for the isolated QA.

This deliberately creates a disposable login only in the isolated QA sandbox.
It never approves legal identity or marks Stripe capabilities active. Stripe's
own test onboarding may still be required before a checkout is possible.
"""
from __future__ import annotations

import logging
import os
import secrets
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import text

from demo_qa_access import qa_relaxed_auth


LOG = logging.getLogger("tickettreat.qa_organizer")
ADMIN_ID = 1  # Require user's existing QA admin, preserve its finance profile.
DEMO_EMAIL = "qa-organizer-20261129@example.test"  # Reserved non-deliverable TLD.
DEMO_NAME = "TicketTreat QA Demo Organizer (TEST ONLY)"
DEMO_ICO = "00000001"  # Synthetic, checksum-valid; NOT an IČO registry assertion.
DEMO_EVENT_TITLE = "QA Stripe checkout - 20 CZK (TEST ONLY)"
LEGACY_DEMO_EVENT_TITLE = "QA Stripe checkout - 10 CZK (TEST ONLY)"
DEMO_EVENT_PRICE = Decimal("20.00")  # Stripe's minimum CZK charge is 15.00.


def seed_qa_organizer(session_factory, merchant_factory=None) -> str:
    """Idempotently create a separate QA organizer; preserve admin #1 data.

    The immutable provisioning intent is committed before a Stripe request.
    Provider identity/verification always remain authoritative.
    """
    if (not qa_relaxed_auth() or
            os.getenv("QA_DEMO_ORGANIZER_SEED", "").strip().lower() != "true"):
        return "disabled"

    from demo_accounts import WebAccount
    from demo_finance import (OrganizerFinanceProfile, OrganizerFinanceAudit,
                              StripeAccountProvision, valid_czech_ico)
    from demo_roles import WebAccountRole, role_for
    from demo_roles import EventOwnership
    from demo_publication import EventPublication
    from db.models import Event

    if not valid_czech_ico(DEMO_ICO):
        raise RuntimeError("invalid_qa_fixture_ico")

    with session_factory() as db:
        with db.begin():
            admin = db.get(WebAccount, ADMIN_ID, with_for_update=True)
            if (admin is None or role_for(db, admin) != "global_admin" or
                    not admin.email or "@" not in admin.email):
                LOG.warning("qa_demo_organizer: missing QA admin/email guard")
                return "admin_unavailable"

            owner = db.query(WebAccount).filter(
                WebAccount.email == DEMO_EMAIL).with_for_update().first()
            if owner is None:
                password = os.getenv("QA_DEMO_ORGANIZER_PASSWORD", "")
                if not 16 <= len(password) <= 128:
                    LOG.warning("qa_demo_organizer: disposable password not configured")
                    return "password_unavailable"
                from demo_auth_security import hash_password
                guest_id = db.execute(text(
                    "INSERT INTO demo_guests (access_token, first_name, last_name, email) "
                    "VALUES (:token, :first, :last, :email) RETURNING id"),
                    {"token": secrets.token_urlsafe(32), "first": "QA",
                     "last": "Organizer", "email": DEMO_EMAIL}).scalar_one()
                owner = WebAccount(email=DEMO_EMAIL,
                    password_hash=hash_password(password),
                    first_name="QA", last_name="Organizer", guest_id=guest_id,
                    contact_preference="email")
                db.add(owner)
                db.flush()
                db.add(WebAccountRole(account_id=owner.id, role="organizer"))
                LOG.info("qa_demo_organizer: created disposable organizer login")
            elif (owner.first_name != "QA" or owner.last_name != "Organizer" or
                  role_for(db, owner) != "organizer"):
                LOG.warning("qa_demo_organizer: reserved login is already in use")
                return "login_conflict"

            owner_id = owner.id

            # Migrate only the exact earlier synthetic QA event. It was 10 CZK,
            # below Stripe's minimum 15 CZK charge. Keep the same event ID and
            # preserve all manually changed events, prices and other sellers.
            old_event = db.query(Event).join(
                EventOwnership, EventOwnership.event_id == Event.id).filter(
                EventOwnership.owner_account_id == owner_id,
                Event.title == LEGACY_DEMO_EVENT_TITLE,
                Event.price == Decimal("10.00"),
                Event.currency == "CZK").first()
            if old_event is not None:
                old_event.price = DEMO_EVENT_PRICE
                old_event.title = DEMO_EVENT_TITLE
                LOG.info("qa_demo_organizer: upgraded synthetic ticket price to Stripe minimum-safe QA amount")

            profile = db.get(OrganizerFinanceProfile, owner_id)
            if profile is not None and (
                profile.legal_name not in {None, DEMO_NAME} or
                profile.ico not in {None, DEMO_ICO} or profile.dic is not None or
                profile.vat_status not in {None, "unverified", "non_payer"} or
                profile.verified_at is not None or profile.stripe_account_id is not None and
                profile.legal_name != DEMO_NAME
            ):
                LOG.warning("qa_demo_organizer: existing owner finance data preserved")
                return "existing_profile_preserved"

            intent = db.get(StripeAccountProvision, owner_id)
            if intent is not None and (
                  intent.country != "CZ" or intent.entity_type != "individual" or
                  intent.dashboard != "full" or intent.display_name != DEMO_NAME or
                  intent.contact_email != admin.email.strip().lower() or
                  (profile is not None and profile.stripe_account_id is not None and
                   profile.stripe_account_id != intent.account_id)):
                LOG.warning("qa_demo_organizer: existing Stripe intent preserved")
                return "existing_intent_preserved"

            if profile is None:
                profile = OrganizerFinanceProfile(owner_account_id=owner_id)
                db.add(profile)

            if profile.legal_name != DEMO_NAME or profile.ico != DEMO_ICO:
                profile.legal_name = DEMO_NAME
                profile.ico = DEMO_ICO
                profile.dic = None
                profile.vat_status = "non_payer"
                profile.verified_at = None
                profile.charges_enabled = False
                profile.payouts_enabled = False
                db.add(OrganizerFinanceAudit(owner_account_id=owner_id,
                    actor_account_id=ADMIN_ID, action="qa_demo_profile_seeded"))

            if intent is None:
                intent = StripeAccountProvision(
                    owner_account_id=owner_id, country="CZ", entity_type="individual",
                    dashboard="full", contact_email=admin.email.strip().lower(),
                    display_name=DEMO_NAME)
                db.add(intent)

            # A clearly marked paid event makes the QA checkout ready to try
            # as soon as Stripe's own test verification becomes active. No
            # real ticket purchase, charge, or accounting entry is created.
            demo_event = db.query(Event).join(
                EventOwnership, EventOwnership.event_id == Event.id).filter(
                EventOwnership.owner_account_id == owner_id,
                Event.title == DEMO_EVENT_TITLE).first()
            if demo_event is None:
                demo_event = Event(
                    title=DEMO_EVENT_TITLE,
                    organizer=DEMO_NAME,
                    description="TEST ONLY: Stripe sandbox ticket purchase for QA. "
                        "Not a real event or an offer to attend.",
                    location="QA / online (test only)",
                    max_participants=30,
                    price=DEMO_EVENT_PRICE, currency="CZK",
                    starts_at=(datetime.now(timezone.utc) +
                               timedelta(days=14)).replace(tzinfo=None),
                    reminder_minutes_before=180,
                    reminder_text="TicketTreat QA - test event only.",
                    reminder_sent=False, is_cancelled=False)
                db.add(demo_event)
                db.flush()
                db.add(EventOwnership(event_id=demo_event.id,
                                      owner_account_id=owner_id))
                db.add(EventPublication(event_id=demo_event.id,
                                        status="published"))
                for language in ("en", "cs", "ru"):
                    db.execute(text("INSERT INTO event_language_settings "
                        "(event_id, language) VALUES (:eid, :language)"),
                        {"eid": demo_event.id, "language": language})
                LOG.info("qa_demo_organizer: published synthetic paid QA event")

            if profile.stripe_account_id is not None:
                LOG.info("qa_demo_organizer: already connected to Stripe sandbox")
                return "already_connected"
            # Keep a snapshot independent of the ORM session after commit.
            setup = (intent.country, intent.entity_type, intent.contact_email,
                     intent.display_name, intent.dashboard, intent.account_id)

    if merchant_factory is None:
        from demo_stripe_provider import create_merchant_account
        merchant_factory = create_merchant_account
    from demo_stripe_sandbox import StripeSandboxError, _ACCOUNT

    try:
        connected = setup[5] or merchant_factory(
            country=setup[0], entity_type=setup[1], email=setup[2],
            name=setup[3], owner_id=owner_id, dashboard=setup[4])
        if not isinstance(connected, str) or not _ACCOUNT.fullmatch(connected):
            raise StripeSandboxError("invalid_test_connected_account")
    except StripeSandboxError:
        LOG.warning("qa_demo_organizer: Stripe sandbox provisioning pending")
        return "stripe_pending"

    with session_factory() as db:
        with db.begin():
            db.get(WebAccount, ADMIN_ID, with_for_update=True)
            profile = db.get(OrganizerFinanceProfile, owner_id)
            intent = db.get(StripeAccountProvision, owner_id)
            if (profile is None or intent is None or
                    profile.legal_name != DEMO_NAME or profile.ico != DEMO_ICO or
                    intent.display_name != DEMO_NAME or
                    profile.stripe_account_id not in {None, connected} or
                    intent.account_id not in {None, connected}):
                LOG.error("qa_demo_organizer: Stripe attachment conflict; no change")
                return "attachment_conflict"
            profile.stripe_account_id = connected
            intent.account_id = connected
            profile.charges_enabled = False
            profile.payouts_enabled = False
            profile.verified_at = None
            db.add(OrganizerFinanceAudit(owner_account_id=owner_id,
                actor_account_id=ADMIN_ID, action="qa_demo_connect_seeded"))

    LOG.info("qa_demo_organizer: test-only profile and Stripe sandbox linked")
    return "connected"
