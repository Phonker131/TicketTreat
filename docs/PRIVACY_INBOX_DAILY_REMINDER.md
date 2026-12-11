# Privacy inbox daily reminders (deployment gate)

Separate from existing GDPR requests submitted through the application. The current production forwarding webhook and application GDPR outbox remain unchanged.

- The controller reviews `privacy@tickettreat.eu`; incoming email remains controller-only. Generic arrival notifications and daily follow-ups contain no sender, body, attachment, subject, counts or thread ID. No Telegram.
- The inbox folder means still open; a read thread is not completed. Controller records the disposition in the restricted register and archives after closure. Only dedicated synthetic test threads may be excluded. If a synthetic thread is reused for a genuine request, remove its exclusion.
- Existing sending-access Resend key cannot list inbox threads (HTTP 401). Do not upgrade the existing application key or expose a full-access credential in logs, source control, chat or the ordinary frontend/backend. Use the narrowest available inbox-read authorization in a dedicated controller-approved worker. Separate domain-scoped send credential. Verify account and team access first.
- Secret variables: PRIVACY_INBOX_ID, PRIVACY_INBOX_READ_KEY, PRIVACY_REMINDER_SEND_KEY, PRIVACY_REMINDER_TO (one verified controller email), PRIVACY_TEST_THREAD_IDS (comma-separated synthetic thread IDs). Configure through protected Railway UI; do not log values. Use only a restricted deployment environment. 
- Offline test: `python scripts/test_privacy_inbox_reminder.py`. With credentials and the controller's address configured, use `python scripts/privacy_inbox_reminder.py --check` to validate read access without sending.
- After controller approves scope and credential handling, use an isolated scheduled worker with no public endpoint; run `python scripts/privacy_inbox_reminder.py` once daily (e.g. 08:00 UTC), test with controlled synthetic open/archived threads. Existing generic alert receiver remains unchanged. Resend idempotency key limits retries for the same Prague calendar day; do not schedule multiple competing workers.
- Monitor exit code, not mailbox contents. HTTP 401/403 is a configuration failure, not proof there are no requests. Do not mark the release complete until actual end-to-end testing succeeds and archive behavior is verified.
- Rollback: disable only this scheduled worker; keep immediate forwarding and app GDPR alerts working.

No legal approval, Meta verification, access scope or live delivery is implied by this implementation.
