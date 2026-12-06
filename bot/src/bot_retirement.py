"""Public-bot retirement guard, independent of the Telegram SDK."""
import os


def public_disabled():
    return os.getenv("TELEGRAM_PUBLIC_DISABLED", "").strip().lower() == "true"


def migration_only():
    return os.getenv("TELEGRAM_MIGRATION_ONLY", "").strip().lower() == "true"


def retired_mode():
    return public_disabled() or migration_only()


def internal_ids(admin_ids):
    try:
        ids = {int(v.strip()) for v in os.getenv("TELEGRAM_INTERNAL_IDS", "").split(",")
               if v.strip()}
    except ValueError:
        return set()
    if len(ids) != 2 or not all(v > 0 for v in ids):
        return set()
    return ids.intersection(admin_ids)


def private_sender(update):
    """Return only real private message/callback senders, never group actors."""
    callback = getattr(update, "callback_query", None)
    message = getattr(callback, "message", None) if callback else getattr(update, "message", None)
    sender = getattr(callback, "from_user", None) if callback else getattr(message, "from_user", None)
    chat = getattr(message, "chat", None)
    if (sender is None or chat is None or chat.type != "private"
            or chat.id != sender.id):
        return None
    return sender
