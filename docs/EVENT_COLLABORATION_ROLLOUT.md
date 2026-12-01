# Event collaborations — review and rollout notes (1 December 2026)

## Scope and compatibility

- An event keeps its single `demo_event_ownership` owner and its canonical event ID.
- At most four independent verified organizers may be invited by **the direct owner or a global admin**, using an opt-in published organizer profile slug. Acceptances are targeted to immutable accounts and require the target's signed-in, MFA-protected session. An invitation expires in 14 days. The target may decline or leave; the owner may revoke.
- Existing team membership is **not** a collaboration and does not give a team member the right to invite another legal organization.
- `organizer_profile` remains the legacy owner-only public API field. The additive `organizer_profiles` array contains public owner and *accepted* partners. No email, guest data, bank details, or private account IDs are included in this public array. The canonical event appears once in search and on both organizer pages once accepted.
- Invitation email and Telegram outboxes are transactionally queued and rechecked immediately before delivery. Recipient identity is sourced from verified web-account/Telegram links, never request-provided Telegram IDs. Notifications use a dashboard link (no bearer invitation tokens).
- Financial and personally identifying event operations remain **owner-only**. Collaborators currently receive public co-organizer attribution and a collaboration inbox, not guest lists, account/team management, financial dashboards, or edit rights. Any future shared permissions need explicit scoped server authorization and data-processing agreements.

## Payment safety for this stage

- There is no Stripe Connect split or real-money transfer in this change.
- While an event has an active accepted collaboration, paid reservations and paid registration-only checkout are rejected server-side with `collaboration_payments_not_enabled`.
- A paid event with already active tickets or pending/confirmed organizer-direct payment reservations cannot activate a new collaboration; resolve existing obligations before changing beneficiaries.
- Free bookings remain unchanged. Previously sold or granted tickets are never silently reallocated; existing historical entries remain intact.
- A separate financial test branch will implement versioned proposals, immutable approvals and allocations before any Stripe integration. The default 50/50 must be explicitly accepted by **each** organization; no unilateral revision and no retroactive reallocation.

## Security/threat model

- A malicious organizer cannot grant themselves access to another organization's event, accept another organization's invitation, or use an invitation to acquire a global role or guest/payment records. The API checks both authenticated session and immutable account ownership.
- Active display requires the current verified, nonbanned organizer identity and an explicitly published public profile. Declined, expired and revoked invitations never appear in public event data.
- A database row lock serializes invitations and acceptances on a single event. A per-event limit (4 active/pending) and daily issuance cap (8) plus per-target cooldown (24 hours) reduce spam and concurrency abuse.
- Audit trail records invite, accept, decline, leave and revoke without storing bearer tokens, private messages or payment credentials.
- The site gateway already enforces same-origin request checks and HttpOnly sessions; do not bypass it when linking this API to the UI.

## Release checklist

1. **Before production:** take and verify an encrypted PostgreSQL backup; rehearse restore in isolated staging and check the current migration ledger. Never use a production DB URL in CI.
2. Run Python unit tests, PostgreSQL integration test `integration_event_collaborations.py`, migration apply twice against disposable Postgres, Next.js build and browser E2E. Confirm no organizer roles or guest data are unintentionally exposed.
3. Review a PR into `release/tickettreat-production` (not legacy `main`). Confirm backend and DB migration readiness on Railway. The frontend is **not** served from this release branch.
4. After the backend is healthy, merge/cherry-pick only reviewed UI changes into `dev/frontend-design`. That branch deploys the live frontend automatically. Confirm `/admin/collaborations`, `/events/{id}` and both `/organizers/{slug}` pages in CS and EN on desktop/mobile.
5. Test free event invitations with two independent QA organizer accounts. Verify a third account cannot invite/accept, accepted partners cannot access financial/guest endpoints, and revocation immediately hides the shared event.
6. Do not enable Stripe live mode until Stripe Connect eligibility, settlement responsibilities, legal agreements, disputes, refunds, and reconciliation are separately approved and tested.

## Failure/rollback

- For an emergency backend problem, revert the release commit via a reviewed follow-up PR. The additive tables can remain unused to preserve audit history. Do not drop them in a blind rollback.
- If the live frontend fails after its **separate** deployment, revert only the relevant commits on `dev/frontend-design`, respecting concurrent design work.
- If a migration itself fails, stop deployment, inspect the transaction/ledger, and restore only from a separately verified backup if necessary. No historical SQL migration edits or force-pushes.
