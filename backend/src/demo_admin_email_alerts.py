"""Private action-needed emails for verified TicketTreat global admins.

Use the existing Resend outbox. Never copy untrusted customer message bodies,
addresses, or credentials into operational alert emails.
"""
from __future__ import annotations

import os
import re
from sqlalchemy.orm import Session


ADMIN_EMAIL_KINDS = {"admin_organizer", "admin_support_new", "admin_support_reply", "admin_privacy"}


def verified_admin_emails(db: Session) -> list[tuple[int, str]]:
    """Resolve real, verified admins, including delegated admins without Telegram."""
    from demo_accounts import WebAccount
    from demo_account_recovery import email_is_verified
    from demo_roles import (GlobalAdminBinding, GlobalAdminDelegation, global_admin_ids,
                            role_for)
    from demo_account_bans import active_ban

    ids = set(global_admin_ids())
    ids.update(account_id for (account_id,) in db.query(GlobalAdminBinding.account_id).all())
    ids.update(account_id for (account_id,) in db.query(GlobalAdminDelegation.account_id).filter(
        GlobalAdminDelegation.revoked_at.is_(None)).all())
    if not ids:
        return []
    recipients = []
    for account in db.query(WebAccount).filter(WebAccount.id.in_(ids)).all():
        if (account.email and role_for(db, account) == "global_admin"
                and email_is_verified(db, account.id) and active_ban(db, account.id) is None):
            recipients.append((account.id, account.email.strip().lower()))
    return recipients


def enqueue_admin_email_alert(db: Session, *, kind: str, notification_id: int,
                              occurrence: str = "") -> int:
    """Queue once per event and recipient, in the surrounding DB transaction."""
    if kind not in ADMIN_EMAIL_KINDS or notification_id <= 0:
        raise ValueError("invalid_admin_email_alert")
    from demo_email import configured, queue_email
    if not configured():
        return 0
    recipients = verified_admin_emails(db)
    for account_id, recipient in recipients:
        # Outbox.notice_id is FK-backed to *event notices* in production.
        # Organizer and support identifiers must be carried in event_key.
        queue_email(db, kind=kind, recipient=recipient,
            event_key=f"admin-email:{kind}:{notification_id}:{occurrence}:{account_id}",
            language="en")
    return len(recipients)


def render_admin_email_alert(row, db: Session) -> dict | None:
    """Recheck permissions and source status at delivery, then render safe copy."""
    if row.kind not in ADMIN_EMAIL_KINDS or row.notice_id is not None:
        return None
    # Strictly bind the queued event to the original recipient admin account.
    match = re.fullmatch(
        rf"admin-email:{re.escape(row.kind)}:([1-9][0-9]*):([0-9]*|received|day(?:3|7|14|20)|due_soon|overdue[0-9]+):([1-9][0-9]*)",
        row.event_key or "",
    )
    if match is None:
        return None
    notification_id, _, account_id = match.groups()
    if dict(verified_admin_emails(db)).get(int(account_id)) != row.recipient:
        return None

    from demo_email import COPY, card, email_shell
    from demo_roles import OrganizerApplication
    from demo_support import SupportTicket, SupportMessage

    base = (os.getenv("WEB_APP_URL", "").strip().rstrip("/") or "https://tickettreat.eu")
    if not base.startswith("https://"):
        base = "https://tickettreat.eu"
    details = ""
    if row.kind == "admin_privacy":
        from datetime import datetime, timezone
        from demo_privacy import PrivacyRequest, response_due_at
        item = db.get(PrivacyRequest, int(notification_id))
        if item is None or item.status != "pending":
            return None
        overdue = response_due_at(item.created_at) <= datetime.now(timezone.utc)
        subject = "TicketTreat: privacy request overdue" if overdue else "TicketTreat: privacy request needs review"
        title = "Privacy request pending"
        lead = "Please coordinate with the designated privacy contact. This alert contains no requester details."
        details = card("Request ID", f"#{item.id}")
        link, button = f"{base}/admin", "Open dashboard"
    elif row.kind == "admin_organizer":
        application = db.get(OrganizerApplication, int(notification_id))
        if application is None or application.status != "pending":
            return None
        subject = "TicketTreat: new organizer application"
        title = "Organizer approval requested"
        lead = "An account submitted an organizer application. Review it before granting access."
        details = card("Account ID", f"#{application.account_id}")
        link, button = f"{base}/admin/organizers", "Review applications"
    else:
        message = db.get(SupportMessage, int(notification_id))
        ticket = db.get(SupportTicket, message.ticket_id) if message else None
        if (message is None or ticket is None or message.author_role != "customer"
                or ticket.account_id != message.author_account_id):
            return None
        subject = ("TicketTreat: new support request" if row.kind == "admin_support_new"
                   else "TicketTreat: new customer reply")
        title = "Support inbox update"
        lead = "A customer sent a support message. Open the protected dashboard to review it."
        details = card("Ticket ID", f"#{ticket.id}")
        link, button = f"{base}/admin/support?ticket={ticket.id}", "Open support inbox"

    html = email_shell(title, lead, '<table role="presentation" style="width:100%">'+details+'</table>',
                       link, button, "This operational notification contains no customer message text.",
                       COPY["en"]["footer"], "en")
    return {"from": os.environ["EMAIL_FROM"].strip(), "to": [row.recipient],
            "subject": subject, "html": html,
            "text": f"{title}\n\n{lead}\n\n{link}\n\nSecurity/support: https://tickettreat.eu/support"}
