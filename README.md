# TicketTreat

**Event discovery, registration, loyalty and QR admission for Czech events — web + Telegram Mini App + bot.**

TicketTreat is an actively deployed, free-pilot event platform at [tickettreat.eu](https://tickettreat.eu). It uses one Next.js web/Mini App frontend, a production-facing FastAPI service, a separately secured legacy Bot API, a Telegram webhook bot and Railway PostgreSQL.

> **Status — 3 December 2026:** TicketTreat is deployed on Railway. Free-event booking is live; Facebook App Review and publication are complete, Facebook login has been enabled and an owner reported a successful real sign-in. Linked-account status fixes #303/#304 were merged; verify deployment success before treating them as live. Stripe card payments/refunds and accounting are being tested in isolated QA, not certified for live charging. Automated CI is not a substitute for real-device acceptance.

## Collaborating on UI & design

UI contributors use `dev/frontend-design` as a working branch. It **does not automatically deploy the live website**. Reviewed frontend PRs target `release/frontend-production`; backend, bot, and backup changes target `release/tickettreat-production`. Railway waits for CI on both production release sources. Never reset a colleague’s branch or edit backup refs. See [frontend collaboration and safe rollback](docs/FRONTEND_COLLABORATION_AND_ROLLBACK.md) and [contribution rules](CONTRIBUTING.md). Verify actual GitHub rules separately; CODEOWNERS alone does not enforce approval.

## Features in the deployed pilot

| Users | Organizers / operations |
| --- | --- |
| Browse Czech events and event details, photos and galleries | Create, edit, publish/cancel events and manage media |
| Sign up, verify email; Google and Facebook web sign-in, Telegram Mini App identity | Owner-scoped event administration, admin MFA and staff check-in |
| Link verified website, Facebook, Google and Telegram identities; view and cancel tickets | Capacity controls, protected QR scans, attendee reporting and CSV |
| Book free tickets, enter waitlists, receive timed offers | Confirmation of externally paid reservations (no platform payments) |
| View attendance and organizer loyalty progress | Event notifications, reminders, support tickets and CMS updates |
| Czech and English interface; payment history in QA | Consent, privacy requests and administrator email notifications |

Organizer loyalty settings and benefits depend on the organizer’s configuration. Paid ticket testing uses isolated Stripe QA; do not infer live charging from test payment success. Apple Wallet rollout is not part of this release.

## Architecture

| Railway service | Function | Code |
| --- | --- | --- |
| Frontend | Website and Telegram Mini App; HttpOnly session BFF | `frontend/` |
| TicketTreat API (previously `Demo API`) | Public production FastAPI for accounts, events, tickets, QR, waitlists, loyalty, support | `backend/src/` |
| Backend | Isolated legacy Bot API; requires private server-to-server key | `backend/src/` |
| Bot | Telegram notifications and commands, HTTPS webhook with Telegram secret header | `bot/src/` |
| Postgres | Production data, Railway private networking (no public TCP proxy) | `backend/src/db/` |
| Encrypted DB Backups | Twice-daily encrypted archive to a private AMS bucket | `ops/backup/`, `scripts/` |
| Pilot Health Monitor | 15-minute site/API health probes | Railway Function |
| Production Incident Alerts | Railway incident notifications to admin Telegram chats | Railway Function |
| TicketTreat Email Forwarding | Inbound email routing and privacy mailbox forwarding | Railway Function |

**Public API:** `/api/v1/*`, e.g. `GET /api/v1/health/ready`. Previously shipped `/demo/*` routes remain supported to prevent breakage of existing tickets, Mini Apps and clients. Never use `/demo/admin/*` to administer production: it is intentionally blocked. The website uses its same-origin `/api/gateway/api/v1/*` BFF with strict origin checks and HttpOnly cookies.

### Local development

Use Python 3.12, Node 22 and an isolated PostgreSQL database (PostgreSQL 16+). Do **not** reuse Railway production credentials or bot tokens.

```sh
python -m pip install -r backend/src/requirements.txt
python -m uvicorn main:app --app-dir backend/src --host 127.0.0.1 --port 8000
```

Set `BACKEND_API_URL=http://127.0.0.1:8000` in `frontend/.env.local`, then:

```sh
cd frontend
npm install
npm run dev
```

Use [`.env.example`](.env.example) as the starting point for development-only variables. The bot is optional for local browser testing; to run it use `pip install -r bot/requirements.txt` and a **separate test Telegram bot**. Production uses `BOT_DELIVERY_MODE=webhook`, a public HTTPS webhook URL and a private Telegram webhook secret.

```sh
PYTHONPATH=backend/src python -m unittest discover -s backend/src/tests -p 'test_*.py' -v
cd frontend && npm run build
```

GitHub Actions additionally runs PostgreSQL integration, Chromium E2E, TypeScript and dependency-audit checks. Always evaluate the complete release gate before switching production branches.

## Deployment & safety

- Production Railway services use a single managed PostgreSQL; public DB TCP access is closed.
- Daily encrypted archives run at 03:00 and 15:00 UTC. A **real production backup** was successfully decrypted and restored into isolated PostgreSQL 18 on 24 October 2026; the temporary service was deleted.
- Incident alerts are delivered to admins through Telegram. A test alert `Deployment.failed — Railway service` at **10:18:33 UTC on 24 October 2026** was a deliberate webhook test, **not evidence of a failed application deployment**.
- The bot switched to a secret-authenticated webhook in production after recurring long-polling 409 conflicts. Test real commands and notifications before opening the pilot.
- Known follow-ups: real-device acceptance, independent backup/key custody verification, isolated Stripe release gates and direct privacy-inbox daily reminders (#302). Legal checklist completion was confirmed by the owner; independent verification of confidential records is not asserted.

See [current pilot release checklist](docs/UNIFIED_RELEASE_GATE.md), [Railway operations](docs/PRODUCTION_OPERATIONS.md), [engineering status](docs/FREE_PILOT_ENGINEERING_STATUS.md), [product roadmap](docs/PRODUCT_ROADMAP_TICKETTREAT.md) and [security audit](docs/SECURITY_AUDIT_2026-10-23.md).

## Git workflow

- `release/tickettreat-production`: Backend, TicketTreat API, Bot and Encrypted DB Backups.
- `release/frontend-production`: live website/Mini App frontend.
- `dev/frontend-design`: collaboration workspace; no direct production deployment.
- `feature/facebook-auth-review`: isolated API staging source; keep while Railway uses it.
- `feature/buyer-payment-history-20261129`: Payments QA API and Web source; keep while Railway uses it.
- `main`: historical GitHub default branch, not deployed. Start from the appropriate release branch.
- Preserve all backup, audit, security evidence, open PR and collaborator branches. Remove only verified obsolete merged branches after checking their exact heads and downstream references.

## License

Apache-2.0; see [LICENSE](LICENSE).
