# TicketTreat — Stripe Connect sandbox integration (draft)

> **Updated 29 November 2026:** The transactional checkout/webhook implementation
> is now in a separate stacked review branch. See
> [STRIPE_CONNECT_PRODUCTION_GATE.md](STRIPE_CONNECT_PRODUCTION_GATE.md)
> for its implemented scope, launch blockers and current operational checklist.
> The below text describes the *previous* sandbox-only preparation snapshot.

**Status: isolated provider primitives and unpaid-QR safety fix. No public payment endpoint, no live charges, no organizer payouts, no Stripe webhooks enabled. Do not deploy or merge until protected-code review and DB/staging tests.**

## Agreed commercial model

- Every ticket seller is the corresponding **verified event organizer**. Direct charges are created in that organizer's connected Stripe account via `Stripe-Account`, never as charges on the TicketTreat platform account.
- Initial TicketTreat application fee is **0**: no `application_fee_amount` is set. Stripe processing fees are distinct and must be reconciled from Stripe balance transactions. Direct charges **do not** guarantee that the platform has no liability for negative balances or disputes; account type and loss liability need independent assessment.
- Live money movement, bank account updates, tax invoices, commission billing and payouts remain OFF.

## Implemented in this draft

1. `demo_stripe_sandbox.py` creates a fully server-derived **test-only** Checkout Session form with exact two-decimal CZK/EUR amount, connected account routing, zero platform fee and an attempt-specific Stripe idempotency key. It rejects live keys, `APP_ENV=production` and untrusted redirects.
2. The sandbox adapter can retrieve the Session from Stripe using the **same connected account**, verify an exact raw-body Connect webhook signature within a five-minute replay window, and compare signed event, independently retrieved Session, event, organizer, guest, account, amount and currency. It accepts only completed **paid** Sessions, not a success-page redirect or a mere Checkout initiation.
3. Admission checks for all website-owner, delegated-staff and legacy development scanning routes refuse unverified paid tickets. QR bearer tokens are withheld from the ticket API and frontend when admission is not eligible; Apple Wallet and ticket emails cannot mint/show unverified QR codes. Existing free-event tickets remain usable.
4. Unit tests use mocks only. They never access Stripe or Railway. The adapter is **not registered as an API route** and cannot charge a customer.

## Still required before an actual sandbox checkout

1. Create a **new versioned PostgreSQL migration** with server-owned Checkout attempts (`event_id`, `guest_id`, `owner_id`, connected account, frozen price/currency, session ID, status, expiry), capacity holds, unique provider IDs, immutable payment events and fail-closed transitions. Test event-row concurrency and webhook duplicate/replay against disposable PostgreSQL.
2. Build authenticated attendee `POST /demo/me/events/{id}/stripe-checkout` with strict CSRF/origin checks, verified account and guest, valid event and invitation, organizer identity/Stripe account ownership, Connect `charges_enabled` and independently verified KYC. Do not let clients choose price, merchant ID, return URL or payment status. Restrict sandbox use to a nonproduction environment.
3. Build raw-body Connect webhook endpoint using `STRIPE_CONNECT_TEST_WEBHOOK_SECRET` (separate from a normal-account endpoint), validate signature and `livemode=false`, deduplicate event IDs and re-fetch the Session. Transactionally confirm the held seat, create a **single** paid QR ticket and append a provider sale ledger record only after verification. Deal with late-success/expired holds, failed payments, retries, chargebacks and manual refunds without overselling. Reconciliation mismatches must enter a non-admission manual-review queue.
4. Reconcile Stripe fees, refunds and payouts from their own provider objects and balance transactions, without guessing VAT or treating a gross charge as an organizer payout. Add independent periodic reconciliation and alerting.
5. Provide a paid-checkout UI which is genuinely disabled until the corresponding event's verified connected account and sandbox backend are ready. After redirect, display *pending confirmation* until a verified webhook posts the ticket.
6. Test Checkout with a **test** connected seller, test cards, duplicate/out-of-order events, refund/dispute flows, false metadata, wrong connected account, concurrent last seat, revoked session and account bans. Complete accountant/legal and owner code review before any live switch.

## Safe configuration on disposable development/staging only

```dotenv
APP_ENV=staging
STRIPE_SANDBOX_ENABLED=false
STRIPE_TEST_SECRET_KEY=
STRIPE_CONNECT_TEST_WEBHOOK_SECRET=
```

Leave `STRIPE_SANDBOX_ENABLED=false` until the complete transactional booking/webhook implementation is tested. Do not copy live or test secrets into chat, code, GitHub PRs, or `NEXT_PUBLIC_` variables. Account links/IDs are not proof of recipient ownership: verify them independently inside Stripe Connect.

Reference: [Stripe's documented direct-charge Checkout flow](https://docs.stripe.com/payments/checkout/migration) and [Checkout webhook fulfillment](https://docs.stripe.com/payments/existing-customers?platform=web&ui=stripe-hosted).
