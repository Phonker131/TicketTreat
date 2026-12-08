"""Durable TicketTreat operational Telegram notifications.

Cancellation, event updates and organizer notices share a database transaction
with the triggering operation. Reminders use organizer-defined intervals and
current bot registrations / signed Mini App identities. No email-based linking,
marketing automation, password codes, or retrospective mass notifications.
"""
from __future__ import annotations

import html
import json
import logging
import os
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import BigInteger, Column, DateTime, Integer, String, Text, and_, or_
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from db.base import Base
from demo_telegram_retirement import (notice_enabled, public_channels_disabled, internal_ids,
    internal_recipient, retirement_message, registered_telegram_ids, migration_report, migration_frontend_ready)

LOG = logging.getLogger("tickettreat.telegram_notifications")
PRAGUE = ZoneInfo("Europe/Prague")
MAX_ATTEMPTS = 6
MAX_RECIPIENTS = 50000


class TelegramReminderBatch(Base):
    """One atomic queueing pass per event, start time and selected interval."""
    __tablename__ = "demo_telegram_reminder_batches"
    event_id = Column(Integer, primary_key=True)
    start_epoch = Column(BigInteger, primary_key=True)
    reminder_minutes = Column(Integer, primary_key=True)
    queued_at = Column(DateTime(timezone=True), nullable=False)


class TelegramNotificationOutbox(Base):
    __tablename__ = "demo_telegram_notification_outbox"

    id = Column(Integer, primary_key=True)
    event_key = Column(String(180), nullable=False, unique=True, index=True)
    kind = Column(String(24), nullable=False)
    telegram_id = Column(BigInteger, nullable=False, index=True)
    event_id = Column(Integer, nullable=False, index=True)
    notice_id = Column(Integer, nullable=True)
    start_epoch = Column(BigInteger, nullable=True)
    reminder_minutes = Column(Integer, nullable=True)
    language = Column(String(2), nullable=False, default="en")
    state = Column(String(20), nullable=False, default="pending", index=True)
    attempts = Column(Integer, nullable=False, default=0)
    next_attempt_at = Column(DateTime(timezone=True), nullable=False)
    last_error = Column(String(200), nullable=True)
    sent_at = Column(DateTime(timezone=True), nullable=True)


def configured() -> bool:
    return bool(os.getenv("TELEGRAM_MINIAPP_BOT_TOKEN", "").strip())


def venue_start(event) -> datetime | None:
    if event.starts_at is None:
        return None
    dt = event.starts_at
    return dt.replace(tzinfo=PRAGUE).astimezone(timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def recipient_ids(db: Session, event_id: int, main) -> list[int]:
    """Active attendees only, deduping bot registrations and signed Mini App links.

    Historical bot registrations with cancelled/invalid QR claims are excluded.
    Do not use DemoGuest.telegram_id: anonymous clients can populate it.
    """
    from demo_broadcast import _audience
    _emails, ids = _audience(db, "event", event_id, main)
    if len(ids) > MAX_RECIPIENTS:
        raise ValueError("telegram_audience_too_large")
    return ids


def _recipient_languages(db: Session, ids: list[int], main) -> dict[int, str]:
    if not ids:
        return {}
    languages = {}
    for offset in range(0, len(ids), 500):
        rows = db.query(main.UserLanguageSetting.telegram_id, main.UserLanguageSetting.language).filter(
            main.UserLanguageSetting.telegram_id.in_(ids[offset:offset + 500])
        ).all()
        for tg_id, lang in rows:
            languages[int(tg_id)] = lang if lang in {"ru", "uk", "cs", "en"} else "en"
    return languages


def _insert_rows(db: Session, rows: list[dict]) -> None:
    if public_channels_disabled():
        from demo_admin_telegram_alerts import KINDS as ADMIN_KINDS
        allowed = ADMIN_KINDS | {"organizer_activity"}
        ids = internal_ids()
        rows = [r for r in rows if r["kind"] == "bot_retirement" or
                (r["kind"] in allowed and int(r["telegram_id"]) in ids)]
    for start in range(0, len(rows), 400):
        # PostgreSQL unique event_key is also safe with several API replicas.
        db.execute(pg_insert(TelegramNotificationOutbox.__table__)
                   .values(rows[start:start + 400])
                   .on_conflict_do_nothing(index_elements=["event_key"]))


def queue_retirement_notices(db: Session, main) -> int:
    """Durably queue one service migration notice per registered Telegram ID."""
    if not notice_enabled() or not configured() or not internal_ids():
        return 0
    # The migration message contains no private data and is independent of
    # the signed owner verification used for privileged internal alerts.
    from demo_admin_telegram_alerts import linked_global_admins
    protected = internal_ids() | {tg_id for _, tg_id in linked_global_admins(db)}
    existing = {int(row[0]) for row in db.query(TelegramNotificationOutbox.telegram_id)
                .filter(TelegramNotificationOutbox.kind == "bot_retirement").all()}
    ids = sorted(registered_telegram_ids(db, main) - protected - existing)
    if len(ids) > MAX_RECIPIENTS:
        raise ValueError("telegram_retirement_audience_too_large")
    if not ids or not migration_frontend_ready():
        return 0
    languages = _recipient_languages(db, ids, main)
    now = datetime.now(timezone.utc)
    if ids:
        LOG.info("Telegram retirement: queueing %d notices", len(ids))
    _insert_rows(db, [{"event_key": f"tg:retirement:v1:{tg_id}",
                       "kind": "bot_retirement", "telegram_id": tg_id,
                       "event_id": 0, "notice_id": None,
                       "language": "cs" if languages.get(tg_id) == "cs" else "en",
                       "state": "pending", "attempts": 0, "next_attempt_at": now}
                      for tg_id in ids])
    return len(ids)


def queue_notice(db: Session, *, notice, event, main) -> int:
    """Atomic with the organizer's event update / cancellation transaction."""
    if not configured():
        return 0
    ids = recipient_ids(db, event.id, main)
    now = datetime.now(timezone.utc)
    languages = _recipient_languages(db, ids, main)
    rows = [
        {
            "event_key": f"tg:notice:{notice.id}:{tg_id}",
            "kind": "event_notice",
            "telegram_id": tg_id,
            "event_id": event.id,
            "notice_id": notice.id,
            "language": languages.get(tg_id, "en"),
            "state": "pending",
            "attempts": 0,
            "next_attempt_at": now,
        }
        for tg_id in ids
    ]
    if rows:
        _insert_rows(db, rows)
    return len(rows)


def queue_ticket_removed(db: Session, event, ticket, main) -> bool:
    """Queue individual removal notification only for signed Telegram linkage.

    Unlike the event-wide audience, the removed person is no longer an
    attendee. Resolve their existing verified Telegram identity directly.
    """
    if not configured():
        return False
    from demo_telegram import DemoTelegramIdentity
    identity=db.query(DemoTelegramIdentity).filter(
        DemoTelegramIdentity.guest_id==ticket.guest_id).first()
    if identity is None:
        return False
    now=datetime.now(timezone.utc)
    langs=_recipient_languages(db,[int(identity.telegram_id)],main)
    _insert_rows(db,[{
        "event_key":f"tg:ticket_removed:{ticket.id}:{int(now.timestamp()*1000000)}",
        "kind":"ticket_removed","telegram_id":int(identity.telegram_id),
        "event_id":int(event.id),"notice_id":None,
        "language":langs.get(int(identity.telegram_id),"en"),
        "state":"pending","attempts":0,"next_attempt_at":now,
    }])
    return True


def reminder_offsets(db: Session, event) -> list[int]:
    """Use modern multi-offset settings, preserving legacy bot custom reminders."""
    from demo_pilot_ops import EventPilotSettings, effective_settings
    configured_settings = db.get(EventPilotSettings, event.id)
    if configured_settings is None:
        legacy = getattr(event, "reminder_minutes_before", None)
        if isinstance(legacy, int) and 15 <= legacy <= 10080:
            return [legacy]
    return effective_settings(db, event.id)["reminder_minutes"]


def queue_reminders_for_event(db: Session, *, event, main, now: datetime | None = None) -> int:
    """Materialize selected future reminder times in a durable, idempotent queue.

    Ran by the worker, not by user-triggered requests. Never backfill old
    historical reminders. The outbox is checked again at delivery time to
    suppress cancellations, changed start times, or withdrawn registration.
    """
    if not configured() or event.is_cancelled:
        return 0
    now = now or datetime.now(timezone.utc)
    start = venue_start(event)
    if start is None or start <= now + timedelta(minutes=15):
        return 0
    offsets = reminder_offsets(db, event)
    # Queue only when an interval becomes due. Batches prevent replaying tens
    # of thousands of inserts every minute for the next seven days.
    upcoming = [
        (int(minutes), start - timedelta(minutes=int(minutes)))
        for minutes in offsets
        if 15 <= int(minutes) <= 10080
        and now - timedelta(minutes=15) <= start - timedelta(minutes=int(minutes)) <= now + timedelta(seconds=75)
    ]
    if not upcoming:
        return 0
    ids = recipient_ids(db, event.id, main)
    if not ids:
        return 0
    languages = _recipient_languages(db, ids, main)
    epoch = int(start.timestamp())
    queued = 0
    for minutes, at in upcoming:
        inserted = db.execute(
            pg_insert(TelegramReminderBatch.__table__).values(
                event_id=event.id, start_epoch=epoch, reminder_minutes=minutes, queued_at=now
            ).on_conflict_do_nothing(
                index_elements=["event_id", "start_epoch", "reminder_minutes"]
            ).returning(TelegramReminderBatch.event_id)
        ).scalar_one_or_none()
        if inserted is None:
            continue
        rows = [
            {
                "event_key": f"tg:reminder:{event.id}:{epoch}:{minutes}:{tg_id}",
                "kind": "reminder",
                "telegram_id": tg_id,
                "event_id": event.id,
                "start_epoch": epoch,
                "reminder_minutes": minutes,
                "language": languages.get(tg_id, "en"),
                "state": "pending",
                "attempts": 0,
                "next_attempt_at": at if at > now else now,
            }
            for tg_id in ids
        ]
        _insert_rows(db, rows)
        queued += len(rows)
    return queued


def _still_registered(db: Session, *, telegram_id: int, event_id: int, main) -> bool:
    """Cheap per-recipient validation right before reminder delivery."""
    from demo_legacy import LegacyTicketClaim
    from demo_telegram import DemoTelegramIdentity

    linked = db.query(main.DemoTicket.id).join(
        DemoTelegramIdentity,
        DemoTelegramIdentity.guest_id == main.DemoTicket.guest_id,
    ).filter(
        DemoTelegramIdentity.telegram_id == telegram_id,
        main.DemoTicket.event_id == event_id,
        main.DemoTicket.ticket_status == "active",
    ).first()
    if linked:
        return True
    legacy = db.query(main.Registration.id).join(
        main.User, main.User.id == main.Registration.user_id,
    ).outerjoin(
        LegacyTicketClaim, LegacyTicketClaim.registration_id == main.Registration.id,
    ).outerjoin(
        main.DemoTicket, main.DemoTicket.id == LegacyTicketClaim.ticket_id,
    ).filter(
        main.User.telegram_id == telegram_id,
        main.Registration.event_id == event_id,
        or_(
            LegacyTicketClaim.registration_id.is_(None),
            main.DemoTicket.ticket_status == "active",
        ),
    ).first()
    return bool(legacy)


COPY = {
    "en": ("Event cancelled", "Event details updated", "Important information from the organizer", "Event reminder",
           "Reason", "Message from the organizer", "Date", "Location", "View event"),
    "cs": ("Akce byla zrušena", "Informace o akci byly změněny", "Důležité informace od pořadatele", "Připomenutí akce",
           "Důvod", "Zpráva od pořadatele", "Datum", "Místo", "Zobrazit akci"),
    "ru": ("Мероприятие отменено", "Информация о мероприятии изменена", "Важная информация от организатора", "Напоминание о мероприятии",
           "Причина", "Сообщение организатора", "Дата", "Место", "Открыть мероприятие"),
    "uk": ("Подію скасовано", "Інформацію про подію оновлено", "Важлива інформація від організатора", "Нагадування про подію",
           "Причина", "Повідомлення організатора", "Дата", "Місце", "Відкрити подію"),
}


def render_message(row: TelegramNotificationOutbox, event, notice) -> tuple[str, dict]:
    """HTML escape event/organizer input before passing to Telegram."""
    lang = row.language if row.language in COPY else "en"
    if row.kind == "checkin_staff":
        heading = "Přístup ke skeneru vstupenek" if lang == "cs" else "Ticket check-in access"
        instructions = ("1. Přihlaste se do svého účtu TicketTreat.\n"
                        "2. Otevřete skener a povolte fotoaparát.\n"
                        "3. Na vstupu skenujte QR kódy; použité vstupenky znovu nepouštějte."
                        if lang == "cs" else
                        "1. Sign in to your own TicketTreat account.\n"
                        "2. Open the scanner and allow camera access.\n"
                        "3. Scan guests' QR codes; do not admit already used tickets again.")
        title = html.escape(str(event.title or "Event")[:180])
        text = f"<b>{heading}</b>\n🎟 <b>{title}</b>"
        if event.starts_at:
            text += f"\n🕒 {venue_start(event).astimezone(PRAGUE).strftime('%d.%m.%Y %H:%M')} (Prague)"
        if event.location:
            text += f"\n📍 {html.escape(str(event.location)[:300])}"
        text += "\n\n" + instructions
        url = (os.getenv("WEB_APP_URL", "").strip().rstrip("/") or "https://tickettreat.eu")
        if not url.startswith("https://"):
            url = "https://tickettreat.eu"
        keyboard = {"inline_keyboard": [[{"text": "Otevřít skener" if lang == "cs" else "Open scanner",
                                          "url": f"{url}/admin/check-in?event={int(event.id)}"}]]}
        return text, keyboard
    cancel, change, announcement, reminder, reason, message, date, location, button = COPY[lang]
    title = html.escape(str(event.title or "Event")[:180])
    if row.kind == "new_event":
        heading = "Nová akce na TicketTreat" if lang == "cs" else "New event on TicketTreat"
        label, body = "", ""
    elif row.kind == "ticket_removed":
        heading={
            "en":"Your registration was cancelled",
            "cs":"Vaše registrace byla zrušena",
            "ru":"Ваша регистрация отменена",
            "uk":"Вашу реєстрацію скасовано",
        }[lang]
        body={
            "en":"The organizer removed your registration. The ticket is no longer valid. If you paid the organizer directly, contact them about a refund.",
            "cs":"Pořadatel zrušil vaši registraci. Vstupenka již neplatí. Pokud jste zaplatili přímo pořadateli, obraťte se na něj kvůli vrácení platby.",
            "ru":"Организатор отменил вашу регистрацию. Билет больше недействителен. Если вы платили напрямую организатору, уточните возврат у него.",
            "uk":"Організатор скасував вашу реєстрацію. Квиток більше не дійсний. Якщо ви платили організатору напряму, зверніться щодо повернення коштів.",
        }[lang]
        label=message
    elif row.kind == "event_notice":
        if notice is None or notice.event_id != event.id:
            raise ValueError("notice_missing")
        if notice.kind not in {"cancel", "change", "announcement"}:
            raise ValueError("notice_invalid")
        heading = {"cancel": cancel, "change": change, "announcement": announcement}[notice.kind]
        label = reason if notice.kind == "cancel" else message
        body = str(notice.message or "").strip()
    else:
        heading = reminder
        label = message
        body = str(getattr(event, "reminder_text", "") or "").strip()
    sections = [
        f"<b>{html.escape(heading)}</b>",
        f"🎟 <b>{title}</b>",
    ]
    if event.starts_at is not None:
        dt = venue_start(event).astimezone(PRAGUE)
        sections.append(f"🕒 {html.escape(date)}: {dt.strftime('%d.%m.%Y %H:%M')} (Europe/Prague)")
    if getattr(event, "location", None):
        sections.append(f"📍 {html.escape(location)}: {html.escape(str(event.location)[:300])}")
    if body:
        sections.append(f"<b>{html.escape(label)}:</b>\n{html.escape(body[:1500])}")
    url = (os.getenv("WEB_APP_URL", "").strip().rstrip("/") or "https://tickettreat.eu")
    if not url.startswith("https://"):
        url = "https://tickettreat.eu"
    link = f"{url}/events/{int(event.id)}"
    keyboard = {"inline_keyboard": [[{"text": "🎟 " + button, "url": link}]]}
    if row.kind == "new_event":
        keyboard["inline_keyboard"].append([{
            "text": "Nastavení upozornění" if lang == "cs" else "Notification settings",
            "web_app": {"url": f"{url}/profile?tab=broadcasts"},
        }])
    return "\n\n".join(sections)[:4000], keyboard


def _send_message(telegram_id: int, text: str, keyboard: dict) -> None:
    token = os.getenv("TELEGRAM_MINIAPP_BOT_TOKEN", "").strip()
    if not token:
        raise RuntimeError("telegram_unavailable")
    body = {
        "chat_id": telegram_id,
        "text": text,
        "parse_mode": "HTML",
        "disable_web_page_preview": True,
        "reply_markup": keyboard,
    }
    request = urllib.request.Request(
        f"https://api.telegram.org/bot{token}/sendMessage",
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=12) as response:
            result = json.loads(response.read().decode("utf-8"))
            if not result.get("ok"):
                raise RuntimeError("telegram_rejected_request")
    except urllib.error.HTTPError as exc:
        if exc.code in {400, 403}:
            raise ValueError("telegram_chat_unavailable") from None
        if exc.code == 429:
            raise RuntimeError("telegram_rate_limited") from None
        raise RuntimeError("telegram_http_%s" % exc.code) from None
    except urllib.error.URLError:
        raise RuntimeError("telegram_network_unavailable") from None


def _deliver_one(db: Session, main) -> bool:
    now = datetime.now(timezone.utc)
    query = db.query(TelegramNotificationOutbox).filter(
        TelegramNotificationOutbox.state == "pending",
        TelegramNotificationOutbox.attempts < MAX_ATTEMPTS,
        TelegramNotificationOutbox.next_attempt_at <= now,
    )
    if not notice_enabled():
        query = query.filter(TelegramNotificationOutbox.kind != "bot_retirement")
    row = query.order_by(TelegramNotificationOutbox.kind == "new_event", TelegramNotificationOutbox.id).with_for_update(skip_locked=True).first()
    if row is None:
        return False
    row.attempts += 1
    try:
        from demo_admin_telegram_alerts import KINDS as ADMIN_KINDS
        event = db.get(main.Event, row.event_id) if row.kind not in ADMIN_KINDS | {"bot_retirement"} else None
        if row.kind == "bot_retirement":
            from demo_admin_telegram_alerts import linked_global_admins
            if not internal_ids() or int(row.telegram_id) in internal_ids() or linked_global_admins(db, int(row.telegram_id)):
                row.state = "skipped"
            else:
                message, keyboard = retirement_message(row.language)
                _send_message(int(row.telegram_id), message, keyboard)
                row.state = "sent"
        elif public_channels_disabled() and (row.kind not in ADMIN_KINDS | {"organizer_activity"}
                                   or not internal_recipient(db, int(row.telegram_id))):
            row.state = "skipped"
        elif row.kind in ADMIN_KINDS:
            from demo_admin_telegram_alerts import render_admin_alert
            lang = _recipient_languages(db, [int(row.telegram_id)], main)
            row.language = lang.get(int(row.telegram_id), "en")
            result = render_admin_alert(db, row)
            if result is None:
                row.state = "skipped"
            else:
                message, keyboard = result
                _send_message(int(row.telegram_id), message, keyboard)
                row.state = "sent"
        elif event is None:
            row.state = "skipped"
        elif row.kind == "event_collab":
            from demo_event_collaborations import render_invitation_telegram
            result = render_invitation_telegram(db, row, event)
            if result is None:
                row.state = "skipped"
            else:
                message, keyboard = result
                _send_message(int(row.telegram_id), message, keyboard)
                row.state = "sent"
        elif row.kind == "checkin_staff":
            from demo_pilot_ops import staff_notification_context
            from demo_telegram import DemoTelegramIdentity
            context = staff_notification_context(db, row.event_key)
            if context is None or context[1].id != row.event_id:
                row.state = "skipped"
            else:
                grant, _event, person = context
                identity = db.query(DemoTelegramIdentity.telegram_id).filter(
                    DemoTelegramIdentity.guest_id == person.guest_id,
                    DemoTelegramIdentity.telegram_id == row.telegram_id).first()
                if identity is None or grant.account_id != person.id:
                    row.state = "skipped"
                else:
                    text, keyboard = render_message(row, event, None)
                    _send_message(int(row.telegram_id), text, keyboard)
                    row.state = "sent"
        elif row.kind == "new_event":
            from demo_event_alerts import can_deliver
            if can_deliver(db, event, main, row.telegram_id):
                text, keyboard = render_message(row, event, None)
                _send_message(int(row.telegram_id), text, keyboard)
                row.state = "sent"
            else:
                row.state = "skipped"
        elif row.kind == "reminder":
            start = venue_start(event)
            offsets = reminder_offsets(db, event)
            if (
                event.is_cancelled or start is None or now >= start
                or int(start.timestamp()) != row.start_epoch
                or row.reminder_minutes not in offsets
                or not _still_registered(db, telegram_id=row.telegram_id, event_id=event.id, main=main)
            ):
                row.state = "skipped"
            else:
                text, keyboard = render_message(row, event, None)
                _send_message(int(row.telegram_id), text, keyboard)
                row.state = "sent"
        elif row.kind == "organizer_chat":
            from demo_event_chat import EventChatThread, EventChatMessage
            from demo_telegram import DemoTelegramIdentity
            message_row = db.get(EventChatMessage, row.notice_id) if row.notice_id else None
            thread = db.get(EventChatThread, message_row.thread_id) if message_row else None
            identity = (db.query(DemoTelegramIdentity).filter(
                DemoTelegramIdentity.guest_id == thread.guest_id,
                DemoTelegramIdentity.telegram_id == row.telegram_id).first()
                if thread else None)
            if (message_row is None or message_row.sender_kind != "organizer"
                    or thread is None or thread.event_id != row.event_id or identity is None):
                row.state = "skipped"
            else:
                link = (os.getenv("WEB_APP_URL", "").strip().rstrip("/")
                        or "https://tickettreat.eu")
                if not link.startswith("https://"):
                    link = "https://tickettreat.eu"
                label = ("Nová zpráva od pořadatele" if row.language == "cs"
                         else "New message from your organizer")
                title = html.escape(str(event.title or "Event")[:180])
                body = f"<b>{html.escape(label)}</b>\n🎟 {title}"
                keyboard = {"inline_keyboard": [[{
                    "text": "Open chat", "url": f"{link}/messages?thread={thread.id}"
                }]]}
                _send_message(int(row.telegram_id), body, keyboard)
                row.state = "sent"
        elif row.kind == "organizer_activity":
            from demo_organizer_telegram import render_organizer_activity
            result = render_organizer_activity(db, row, event, main)
            if result is None:
                row.state = "skipped"
            else:
                message, keyboard = result
                _send_message(int(row.telegram_id), message, keyboard)
                row.state = "sent"
        elif row.kind == "ticket_removed":
            text, keyboard = render_message(row, event, None)
            _send_message(int(row.telegram_id), text, keyboard)
            row.state = "sent"
        elif row.kind == "event_notice":
            from demo_email import EventNotice
            notice = db.get(EventNotice, row.notice_id)
            if notice is None or (event.is_cancelled and notice.kind != "cancel"):
                row.state = "skipped"
            else:
                text, keyboard = render_message(row, event, notice)
                _send_message(int(row.telegram_id), text, keyboard)
                row.state = "sent"
        else:
            row.state = "skipped"
        if row.state == "sent":
            row.sent_at = datetime.now(timezone.utc)
            row.last_error = None
    except ValueError:
        row.state = "skipped"
        row.last_error = "chat_unavailable_or_invalid_notice"
    except Exception as exc:
        # Never log bot tokens, chat IDs, message contents or secrets.
        row.last_error = str(exc)[:200]
        if row.attempts >= MAX_ATTEMPTS:
            row.state = "failed"
        else:
            delay = 90 if str(exc) == "telegram_rate_limited" else min(3600, 15 * (2 ** row.attempts))
            row.next_attempt_at = now + timedelta(seconds=delay)
    db.commit()
    return True


def _materialize_upcoming(db: Session, main) -> int:
    now = datetime.now(timezone.utc)
    local = now.astimezone(PRAGUE).replace(tzinfo=None)
    events = db.query(main.Event).filter(
        main.Event.starts_at >= local + timedelta(minutes=15),
        main.Event.starts_at <= local + timedelta(days=8),
        or_(main.Event.is_cancelled.is_(False), main.Event.is_cancelled.is_(None)),
    ).order_by(main.Event.starts_at, main.Event.id).limit(5000).all()
    total = 0
    for event in events:
        total += queue_reminders_for_event(db, event=event, main=main, now=now)
    db.commit()
    return total


_started = False
_start_lock = threading.Lock()


def install_notification_worker(app, session_factory, main) -> None:
    @app.on_event("startup")
    def start_telegram_notification_worker():
        global _started
        if not configured() or os.getenv("DEMO_ISOLATED_API", "false").lower() != "true":
            LOG.info("Telegram operational notifications disabled/not configured.")
            return
        with _start_lock:
            if _started:
                return
            _started = True

        def run():
            LOG.info("TicketTreat Telegram operational notification worker started.")
            last_sync = 0.0
            last_report = None
            while True:
                try:
                    if time.monotonic() - last_sync >= 60:
                        with session_factory() as db:
                            if notice_enabled() or public_channels_disabled():
                                from sqlalchemy import func
                                report = migration_report(db, main)
                                report["notice_states"] = dict(db.query(
                                    TelegramNotificationOutbox.state, func.count(TelegramNotificationOutbox.id)
                                ).filter(TelegramNotificationOutbox.kind == "bot_retirement")
                                .group_by(TelegramNotificationOutbox.state).all())
                                snapshot = json.dumps(report, sort_keys=True)
                                if snapshot != last_report:
                                    LOG.warning("Telegram retirement readiness: %s", snapshot)
                                    last_report = snapshot
                                queue_retirement_notices(db, main)
                                db.commit()
                        if not public_channels_disabled():
                            from demo_event_alerts import queue_public_events
                            with session_factory() as db:
                                queue_public_events(db, main, datetime.now(timezone.utc))
                                db.commit()
                            with session_factory() as db:
                                _materialize_upcoming(db, main)
                        last_sync = time.monotonic()
                    # Rate-limited to 5 msg/sec; Telegram group limits can be lower.
                    for _ in range(5):
                        with session_factory() as db:
                            if not _deliver_one(db, main):
                                break
                        time.sleep(0.2)
                except Exception:
                    LOG.exception("Telegram operational notification worker cycle failed")
                time.sleep(1)

        threading.Thread(target=run, daemon=True, name="tickettreat-telegram-notifications").start()
