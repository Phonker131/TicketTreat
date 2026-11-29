"""One-shot, reversible-by-data-review test seller fixture for the isolated QA.

This intentionally does NOT grant a role, create a login, approve legal identity,
or mark Stripe capabilities active. A sandbox account may still require Stripe's
own test onboarding before a checkout is possible.
"""
from __future__ import annotations

import logging
import os

from demo_qa_access import qa_relaxed_auth


LOG = logging.getLogger("tickettreat.qa_organizer")
OWNER_ID = 1  # The owner's existing disposable QA account; no new password.
DEMO_NAME = "TicketTreat QA Demo Organizer (TEST ONLY)"
DEMO_ICO = "00000001"  # Synthetic, checksum-valid; NOT an IČO registry assertion.


def seed_qa_organizer(session_factory, merchant_factory=None) -> str:
    """Idempotently seed only QA account #1; refuse to overwrite real details.

    The immutable provisioning intent is committed before a Stripe request.
    Provider identity/verification always remain authoritative.
    """
    if (not qa_relaxed_auth() or
            os.getenv("QA_DEMO_ORGANIZER_SEED", "").strip().lower() != "true"):
        return "disabled"

    from demo_accounts import WebAccount
    from demo_finance import (OrganizerFinanceProfile, OrganizerFinanceAudit,
                              StripeAccountProvision, valid_czech_ico)
    from demo_roles import role_for

    if not valid_czech_ico(DEMO_ICO):
        raise RuntimeError("invalid_qa_fixture_ico")

    with session_factory() as db:
        with db.begin():
            owner = db.get(WebAccount, OWNER_ID, with_for_update=True)
            if (owner is None or role_for(db, owner) != "global_admin" or
                    not owner.email or "@" not in owner.email):
                LOG.warning("qa_demo_organizer: missing owner or admin/email guard")
                return "owner_unavailable"

            profile = db.get(OrganizerFinanceProfile, OWNER_ID)
            if profile is not None and (
                profile.legal_name not in {None, DEMO_NAME} or
                profile.ico not in {None, DEMO_ICO} or profile.dic is not None or
                profile.vat_status not in {None, "unverified", "non_payer"} or
                profile.verified_at is not None or profile.stripe_account_id is not None and
                profile.legal_name != DEMO_NAME
            ):
                LOG.warning("qa_demo_organizer: existing owner finance data preserved")
                return "existing_profile_preserved"

            intent = db.get(StripeAccountProvision, OWNER_ID)
            if intent is not None and (
                  intent.country != "CZ" or intent.entity_type != "individual" or
                  intent.dashboard != "full" or intent.display_name != DEMO_NAME or
                  intent.contact_email != owner.email.strip().lower() or
                  (profile is not None and profile.stripe_account_id is not None and
                   profile.stripe_account_id != intent.account_id)):
                LOG.warning("qa_demo_organizer: existing Stripe intent preserved")
                return "existing_intent_preserved"

            if profile is None:
                profile = OrganizerFinanceProfile(owner_account_id=OWNER_ID)
                db.add(profile)

            if profile.legal_name != DEMO_NAME or profile.ico != DEMO_ICO:
                profile.legal_name = DEMO_NAME
                profile.ico = DEMO_ICO
                profile.dic = None
                profile.vat_status = "non_payer"
                profile.verified_at = None
                profile.charges_enabled = False
                profile.payouts_enabled = False
                db.add(OrganizerFinanceAudit(owner_account_id=OWNER_ID,
                    actor_account_id=OWNER_ID, action="qa_demo_profile_seeded"))

            if intent is None:
                intent = StripeAccountProvision(
                    owner_account_id=OWNER_ID, country="CZ", entity_type="individual",
                    dashboard="full", contact_email=owner.email.strip().lower(),
                    display_name=DEMO_NAME)
                db.add(intent)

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
            name=setup[3], owner_id=OWNER_ID, dashboard=setup[4])
        if not isinstance(connected, str) or not _ACCOUNT.fullmatch(connected):
            raise StripeSandboxError("invalid_test_connected_account")
    except StripeSandboxError:
        LOG.warning("qa_demo_organizer: Stripe sandbox provisioning pending")
        return "stripe_pending"

    with session_factory() as db:
        with db.begin():
            db.get(WebAccount, OWNER_ID, with_for_update=True)
            profile = db.get(OrganizerFinanceProfile, OWNER_ID)
            intent = db.get(StripeAccountProvision, OWNER_ID)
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
            db.add(OrganizerFinanceAudit(owner_account_id=OWNER_ID,
                actor_account_id=OWNER_ID, action="qa_demo_connect_seeded"))

    LOG.info("qa_demo_organizer: test-only profile and Stripe sandbox linked")
    return "connected"
