"""Two-phase retirement of the public TicketTreat Telegram service.

The public bot token remains available for explicitly allowlisted, verified
global administrators. Rollout flags default to false.
"""
import os
import json
import urllib.request

MIGRATION_READY_URL = "https://tickettreat.eu/api/telegram-retirement-ready"

from fastapi import HTTPException


def notice_enabled() -> bool:
    return os.getenv("TELEGRAM_RETIREMENT_NOTICE", "").strip().lower() == "true"


def public_disabled() -> bool:
    return os.getenv("TELEGRAM_PUBLIC_DISABLED", "").strip().lower() == "true"


def migration_only() -> bool:
    return os.getenv("TELEGRAM_MIGRATION_ONLY", "").strip().lower() == "true"


def public_channels_disabled() -> bool:
    return public_disabled() or migration_only()


def migration_frontend_ready() -> bool:
    """Fail closed until the existing-account recovery page is deployed."""
    if not migration_only() or public_disabled():
        return False
    try:
        from demo_telegram_oidc import credentials
        credentials()
        request = urllib.request.Request(MIGRATION_READY_URL, headers={"Accept": "application/json", "Cache-Control": "no-cache"})
        with urllib.request.urlopen(request, timeout=5) as response:
            if response.geturl() != MIGRATION_READY_URL or response.status != 200:
                return False
            return json.loads(response.read(4096)) == {"telegram_migration_ready": True, "version": 1}
    except Exception:
        return False


def require_migration_identity(db, main, telegram_id: int) -> None:
    """During retirement accept signed proof only for a pre-existing Telegram user."""
    if not migration_only():
        return
    from demo_telegram import DemoTelegramIdentity
    if (db.query(DemoTelegramIdentity.telegram_id).filter(
            DemoTelegramIdentity.telegram_id == telegram_id).first() is None
            and db.query(main.User.telegram_id).filter(
                main.User.telegram_id == telegram_id).first() is None):
        raise HTTPException(410, "telegram_public_service_retired")


def require_public_booking() -> None:
    if public_channels_disabled():
        raise HTTPException(410, "telegram_public_service_retired")


def internal_ids() -> set[int]:
    """Fail closed: exactly two distinct positive Telegram IDs must be configured."""
    try:
        ids = {int(v.strip()) for v in os.getenv("TELEGRAM_INTERNAL_IDS", "").split(",")
               if v.strip()}
    except ValueError:
        return set()
    return ids if len(ids) == 2 and all(v > 0 for v in ids) else set()


def require_public_telegram() -> None:
    if public_disabled():
        raise HTTPException(410, "telegram_public_service_retired")


def internal_recipient(db, telegram_id: int) -> bool:
    if int(telegram_id) not in internal_ids():
        return False
    from demo_admin_telegram_alerts import linked_global_admins
    from demo_account_bans import active_ban
    return any(active_ban(db, account_id) is None
               for account_id, _ in linked_global_admins(db, int(telegram_id)))


def retirement_message(language: str) -> tuple[str, dict]:
    if language == "cs":
        text = ("<b>TicketTreat se přesouvá na web</b>\n\n"
                "Veřejný Telegram bot byl ukončen. Vstupenky a rezervace zůstávají "
                "zachovány. Na webu používejte svůj stávající účet. Pokud máte přístup "
                "jen přes Telegram, přesuňte si stávající účet; nevytvářejte "
                "duplicitní účet. Pokud potřebujete pomoc, kontaktujte podporu.")
        label, support, migrate = "Otevřít TicketTreat", "Podpora", "Přenést účet / přidat e-mail"
    else:
        text = ("<b>TicketTreat is moving to the website</b>\n\n"
                "The public Telegram bot has closed. Your tickets and "
                "registrations will be preserved. Use your existing account on the website. "
                "If you only have Telegram access, migrate your existing account; "
                "do not create a duplicate account. Contact support if you "
                "need help.")
        label, support, migrate = "Open TicketTreat", "Support", "Migrate account / add email"
    return text, {"inline_keyboard": [[{"text": label, "url": "https://tickettreat.eu"}],
                                      [{"text": migrate, "url": "https://tickettreat.eu/login?telegram_migration=1"}],
                                      [{"text": support, "url": "https://tickettreat.eu/support"}]]}


def registered_telegram_ids(db, main) -> set[int]:
    from demo_telegram import DemoTelegramIdentity
    legacy = db.query(main.User.telegram_id).filter(main.User.telegram_id > 0).all()
    linked = db.query(DemoTelegramIdentity.telegram_id).filter(
        DemoTelegramIdentity.telegram_id > 0).all()
    return {int(row[0]) for row in legacy + linked}


def migration_report(db, main) -> dict:
    """Conservative aggregate readiness report. No personal data in output.

    A signed Telegram link and verified website email are required for an
    account to be counted as ready. This is intentionally stricter than
    inferring account ownership from unverified legacy email.
    """
    from demo_telegram import DemoTelegramIdentity
    from demo_accounts import WebAccount
    from demo_account_recovery import VerifiedEmail
    registered = registered_telegram_ids(db, main) - internal_ids()
    ready = {int(row[0]) for row in db.query(DemoTelegramIdentity.telegram_id)
             .join(WebAccount, WebAccount.guest_id == DemoTelegramIdentity.guest_id)
             .join(VerifiedEmail, VerifiedEmail.account_id == WebAccount.id)
             .filter(WebAccount.email.isnot(None)).all()}
    return {"registered": len(registered), "verified_website_email": len(registered & ready),
            "needs_migration_review": len(registered - ready),
            "internal_admin_allowlist_valid": len(internal_ids()) == 2,
            "verified_internal_recipients": sum(internal_recipient(db, i) for i in internal_ids())}
