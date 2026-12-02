"""One-shot privacy inbox reminder for a private scheduled worker.

Never output message content or metadata. Only the controller may receive the
fixed notification. The inbox folder is the pending queue; reading is not closure.
Requires a separately stored inbox-read credential and domain-scoped sending key.
"""
import argparse
import datetime as dt
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from zoneinfo import ZoneInfo

API = "https://api.resend.com"
UUID = re.compile(r"[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}", re.I)
ADDRESS = re.compile(r"[^\s,;<>@]+@[^\s,;<>@]+\.[^\s,;<>@]+")


class ReminderError(Exception):
    pass


def checked_id(value):
    if not isinstance(value, str) or not UUID.fullmatch(value):
        raise ReminderError("invalid inbox identifier")
    return value.lower()


def request(method, path, key, payload=None, idempotency=None):
    if not key:
        raise ReminderError("missing private credential")
    headers = {"Authorization": "Bearer " + key, "Content-Type": "application/json",
               "User-Agent": "TicketTreat-Privacy-Reminder/1.0"}
    if idempotency:
        headers["Idempotency-Key"] = idempotency
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(API + path, data=data, headers=headers, method=method)
    try:
        # Never follow redirects with credentials; the target host is fixed.
        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *args, **kwargs):
                return None
        with urllib.request.build_opener(NoRedirect()).open(req, timeout=15) as result:
            raw = result.read(2_000_001)
            if len(raw) > 2_000_000:
                raise ReminderError("provider response too large")
            return json.loads(raw)
    except urllib.error.HTTPError as error:
        raise ReminderError(f"provider HTTP {error.code}") from None
    except (OSError, ValueError):
        raise ReminderError("provider request failed") from None


def pending(inbox_id, excluded, read_key, call=request):
    inbox_id = checked_id(inbox_id)
    excluded = {checked_id(x) for x in excluded}
    after = None
    cursors = set()
    for _ in range(100):
        params = {"limit": 100}
        if after:
            params["after"] = after
        # The API's documented default folder is inbox, not archive/spam/trash/sent.
        page = call("GET", f"/inboxes/{inbox_id}/threads?" + urllib.parse.urlencode(params), read_key)
        if not isinstance(page, dict) or not isinstance(page.get("data"), list):
            raise ReminderError("unexpected provider response")
        rows = page["data"]
        more = page.get("has_more")
        if more not in (True, False):
            raise ReminderError("invalid pagination response")
        for thread in rows:
            if not isinstance(thread, dict):
                raise ReminderError("invalid thread metadata")
            ident = checked_id(thread.get("id"))
            if thread.get("folder") == "inbox" and ident not in excluded:
                return True
        if not more:
            return False
        if not rows:
            raise ReminderError("incomplete pagination")
        after = checked_id(rows[-1].get("id"))
        if after in cursors:
            raise ReminderError("pagination loop")
        cursors.add(after)
    raise ReminderError("pagination safety limit")


def run(env, check=False, call=request, day=None):
    inbox = checked_id(env.get("PRIVACY_INBOX_ID"))
    excluded = [x.strip() for x in env.get("PRIVACY_TEST_THREAD_IDS", "").split(",") if x.strip()]
    read_key = env.get("PRIVACY_INBOX_READ_KEY")
    if not read_key:
        raise ReminderError("missing inbox read credential")
    # Validate sending configuration before inspecting any inbox.
    recipient = env.get("PRIVACY_REMINDER_TO", "").strip()
    if not ADDRESS.fullmatch(recipient):
        raise ReminderError("configure exactly one controller mailbox")
    send_key = env.get("PRIVACY_REMINDER_SEND_KEY")
    if not check and not send_key:
        raise ReminderError("missing sending credential")
    if not pending(inbox, excluded, read_key, call):
        return False
    if check:
        return True
    day = day or dt.datetime.now(ZoneInfo("Europe/Prague")).date().isoformat()
    result = call("POST", "/emails", send_key, {
        "from": "TicketTreat <contact@tickettreat.eu>",
        "to": [recipient],
        "subject": "TicketTreat: privacy inbox review reminder",
        "text": "Please review outstanding messages in the privacy inbox and record decisions in the restricted register. Archive a conversation only after its handling is complete. This reminder contains no requester information."
    }, idempotency="tt-privacy-inbox-daily-" + day)
    if not isinstance(result, dict) or not isinstance(result.get("id"), str):
        raise ReminderError("sending acceptance not verified")
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="read-only preflight; never send")
    args = parser.parse_args()
    try:
        run(os.environ, check=args.check)
    except ReminderError as error:
        print("Privacy inbox reminder failed: " + str(error), file=sys.stderr)
        return 1
    # Intentionally do not disclose whether any open threads existed.
    print("Privacy inbox reminder preflight complete" if args.check else "Privacy inbox reminder cycle complete")
    return 0


if __name__ == "__main__":
    sys.exit(main())
