# Public Telegram retirement (2026-12-06)

This is a two-phase release. Flags default to disabled. Do not delete the bot,
revoke its token, delete Telegram identities, or merge accounts by guessed email.

1. Deploy tested code without flags. Verify that existing web login and private
   admin alerts still work.
2. On API and Bot set `TELEGRAM_INTERNAL_IDS` to the same two verified owner Telegram
   IDs. Bot IDs must also be in its existing ADMIN_IDS. Never commit actual IDs.
3. On API set `TELEGRAM_RETIREMENT_NOTICE=true`. The operational outbox queues a
   bilingual notice once per registered Telegram ID (legacy and Mini App),
   excluding the two owners. Set TELEGRAM_MIGRATION_ONLY=true on Bot to close
   legacy chat commands while preserving the explicit account-migration button.
   Keep API public authentication enabled until migration is verified; operational
   notifications remain available for users who still need to migrate.
   Check outbox counts grouped by state for kind='bot_retirement'; blocked chats
   may be skipped and network failures retried. Telegram sendMessage has no
   provider idempotency guarantee across a crash after send but before commit.
4. Verify account recovery, email login and ticket visibility, using aggregate
   migration_report(db, main) and manual resolution of legacy registration and
   payment collisions. Do not close public Telegram auth until every affected
   active ticket/account has a verified alternative and support route.
5. Set `TELEGRAM_PUBLIC_DISABLED=true` on API and Bot. Public command/callback
   dispatch is blocked; public Mini App, browser and OIDC login are disabled.
   Public broadcast/operational Telegram deliveries are suppressed. Only
   allowlisted, verified global admins receive internal admin/organizer activity
   notifications. Public bot replies point to website/support.
6. Disable the Main Mini App in BotFather manually (the Bot API cannot remove
   that profile entry); verify web login, legacy links, event reminders by email,
   two-owner notifications and the non-admin redirect. Do not remove historical
   identity/ticket data. Roll back via flag removal if account access fails.

No live customer messaging or access change is performed by merging this code
without enabling the flags. API and Bot must be deployed together for phase 2.
