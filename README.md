# TicketTreat

**Event discovery, ticketing, organizer tools and QR admission for Czech events.** Web, Telegram Mini App and bot.

Live website: [tickettreat.eu](https://tickettreat.eu).

> This GitHub default branch is a historical source baseline, **not the source deployed to Railway**. Current code, development instructions and operational documentation are in the release branches below. Do not deploy from `main`.

## Current repository navigation (3 December 2026)

| Branch | Purpose |
| --- | --- |
| [release/frontend-production](https://github.com/Phonker131/TicketTreat/tree/release/frontend-production) | Live Next.js website and Mini App |
| [release/tickettreat-production](https://github.com/Phonker131/TicketTreat/tree/release/tickettreat-production) | FastAPI, legacy Bot Backend, Telegram Bot and backup worker |
| [dev/frontend-design](https://github.com/Phonker131/TicketTreat/tree/dev/frontend-design) | Shared UI/design workspace; no direct live deploy |
| [feature/facebook-auth-review](https://github.com/Phonker131/TicketTreat/tree/feature/facebook-auth-review) | Isolated API staging |
| [feature/buyer-payment-history-20261129](https://github.com/Phonker131/TicketTreat/tree/feature/buyer-payment-history-20261129) | Isolated Stripe Payments QA |
| backup/* | Historical source snapshots, not database backups |

Use reviewed PRs targeting the appropriate release branch. Both production Railway sources wait for CI. Do not force-reset colleague work or delete deployed, open-PR, audit or backup branches.

## Product status

The free-event platform includes account registration and email verification, Google/Facebook sign-in, Telegram integration, tickets, organizer management, QR scanning, loyalty, support and notifications. Facebook App Review and publication are complete, and real sign-in was reported successful by the owner. Stripe payment and refund workflows are in isolated QA; successful test payments do not authorize live charging. Czech and English are the supported public interface languages. See release documentation for verified deployment and acceptance status.

## Documentation

- [Current README / local development](https://github.com/Phonker131/TicketTreat/blob/release/tickettreat-production/README.md)
- [Contribution guide](https://github.com/Phonker131/TicketTreat/blob/release/tickettreat-production/CONTRIBUTING.md)
- [Frontend collaboration and rollback](https://github.com/Phonker131/TicketTreat/blob/release/tickettreat-production/docs/FRONTEND_COLLABORATION_AND_ROLLBACK.md)
- [Railway operations and disaster recovery](https://github.com/Phonker131/TicketTreat/blob/release/tickettreat-production/docs/PRODUCTION_OPERATIONS.md)
- [Release checklist](https://github.com/Phonker131/TicketTreat/blob/release/tickettreat-production/docs/UNIFIED_RELEASE_GATE.md)

For local development, check out the relevant release branch and follow its README using an isolated database and test credentials. Never commit production secrets or user data.

## License

See [LICENSE](LICENSE).
