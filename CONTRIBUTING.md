# Contributing to TicketTreat

TicketTreat uses two production branches: `release/tickettreat-production` for Backend/API/Bot/backups and `release/frontend-production` for the website. `main` is the historical default, not a deployment source. A merge to either release branch can trigger a real deployment after CI.

## Frontend/design collaboration

The existing Railway Frontend follows **`release/frontend-production`** and serves `https://tickettreat.eu`. `dev/frontend-design` is a collaboration workspace, not a live preview. Branch from the current relevant release and use reviewed PRs; never force-reset shared design work. UI files may be edited within scope; database, auth and security protocols remain owner-reviewed.

**Snapshot for code rollback:** `backup/production-2026-10-31-pre-collaboration` at `acfc225881b519b5a77b7fa71e5135ecb0dba8cf`. This is **source only**, not a PostgreSQL data backup. Do not push to or delete it.

Full step-by-step instructions: [frontend/design collaboration and rollback](docs/FRONTEND_COLLABORATION_AND_ROLLBACK.md).

## Safe collaboration

1. For UI work, use `dev/frontend-design` or a short-lived branch from `release/frontend-production`.
2. Test locally; avoid auth, gateway, secrets, dependencies and CI changes without owner review.
3. Open a PR targeting `release/frontend-production` for frontend changes and `release/tickettreat-production` for server/bot changes. Coordinate compatible API/UI changes in paired PRs.
4. Review the diff, wait for required CI and check Railway deployment SUCCESS; verify mobile and desktop on the live site.
5. The repo owner coordinates production releases, data migrations, secret rotation and rollback. Preserve colleague branches, backup refs, and staging/QA deployment sources.

### Restricted areas — get approval before changing

Database connections, schema, migrations, SQL locks and capacity constraints; password hashing; sessions and HttpOnly cookies; Google/Facebook OAuth and Telegram signature verification; access roles and privileged MFA; account linking; QR check-in; identity/privacy exports; token handling; backup encryption and restoration; security response headers; CI/deployment configuration.

See [`docs/CRITICAL_CODE_AREAS.md`](docs/CRITICAL_CODE_AREAS.md) and [`.github/CODEOWNERS`](.github/CODEOWNERS) for specific files and their risks.

**Important:** A source comment or CODEOWNERS entry is not a technical access restriction. The owner must separately activate branch protection/rulesets requiring PRs, passing checks and code-owner approvals. Do not treat these notices as evidence that the repository is protected.

### Database changes

- Never edit an already applied SQL migration: `backend/migrations/apply.py` verifies checksums and requires immutable history.
- Add a new sequential migration **only** after DBA/owner review and backup + restoration planning.
- Do not run schema-changing or destructive scripts against production from a local machine or a PR.
- Test with an isolated database and the PostgreSQL integration suite; document rollback/forward recovery.

### Security changes

- Preserve HttpOnly/Secure/SameSite cookies, origin/CSRF checks, hashed credentials, signed Telegram `initData`, role/ownership rules, rate limits and QR replay protection.
- Never expose raw session tokens, API keys, personal data, DB URLs, or backup encryption keys in commits, tests, screenshots or logs.
- Do not disable security tests, remove authorization checks or weaken production CSP/security headers without an explicit risk review.
- Never use real production user data for local testing.

### PR review

Explain user-facing changes, security/DB implications (or explicitly say **none**), the tests run, and any migration or deployment risk. Use the PR template. If a protected file must change, request review from `@Phonker131` before merging.

Payment processing changes belong in isolated Stripe QA until the explicit live-payment release gate passes. Apple Wallet changes require separate approval.
