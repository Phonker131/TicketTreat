# TicketTreat — Stripe Connect production gate (29 Nov 2026)

**Status: code implemented for review; payments OFF. NOT RELEASED OR LIVE-READY.**
This document supersedes the remaining-work list in
`STRIPE_CONNECT_SANDBOX_ROLLOUT.md`. The new changes depend on finance/legal
foundation PR #215 and sandbox PR #243. Do not merge/deploy before code-owner
review and isolated PostgreSQL staging/migration verification.

## Commercial model

- Each organizer is the verified **merchant of record** and payment recipient.
  TicketTreat creates **direct Stripe Connect charges** using the connected
  account ID; initial TicketTreat application commission is **0%**. Stripe fees,
  dispute liability and negative-balance liability are *not* waived.
- Organizer legal/tax details and a published, accepted seller contract are
  launch prerequisites. Server verifies provider account charge/payout state;
  a stored Stripe ID alone is never considered sufficient.
- Owners must still choose **full independent Dashboard** vs **Express** seller
  onboarding, fee payer and negative balance/dispute liability. Some Express
  direct-charge arrangements remain in public preview; do not assume they are
  generally available. No connected organizers were listed in the current
  linked **live** platform account during the investigation.

## Implemented in this branch

1. Forward-only SQL migration and ORM for immutable Checkout attempts with
   frozen seller/price/currency, event-row-serialized 35-minute holds, unique
   Checkout sessions and PaymentIntents, and deduplicated webhook receipts.
2. Authenticated, CSRF-gated purchase route derives all sensitive payment
   fields from the database, checks event visibility/invitation, remaining
   capacity, booking cutoff, organizer finance verification, accepted published
   contract and real Stripe account readiness. Browser retries reuse one
   idempotent attempt. Clients cannot set amount, merchant or redirect URL.
3. Direct seller-owned hosted Checkout; no `application_fee_amount` or platform
   custody. Only signed Connect webhooks plus a separately retrieved *paid*
   Checkout Session may produce one QR ticket and one immutable ledger sale.
4. Signed and independently verified `charge.refunded` events record cumulative
   refund **deltas**. A full refund invalidates the ticket; a partial refund
   remains ledger-only until policy review.
5. Late paid, oversubscribed or invalid-state sessions are recorded as real
   revenue in a **manual-review queue without a valid ticket**. The seller can
   view exceptions only through an MFA-unlocked, tenant-isolated finance route.
6. Unpaid paid-event QR issuance through old free signup or automatic waitlist
   promotion has been disabled. Canceling a Stripe-paid ticket without the
   verified refund workflow is rejected.
7. Frontend shows direct-to-organizer Stripe Checkout only for enabled sellers,
   checks for webhook fulfilment after return, and refuses untrusted redirects.

## Safe server configuration

```dotenv
APP_ENV=staging
STRIPE_CHECKOUT_MODE=disabled
STRIPE_SANDBOX_ENABLED=false
STRIPE_TEST_SECRET_KEY=
STRIPE_CONNECT_TEST_WEBHOOK_SECRET=
STRIPE_PUBLIC_WEB_ORIGIN=https://tickettreat.eu

# Separate production controls; never switch on before independent approval.
STRIPE_LIVE_CHECKOUT_APPROVED=NO
STRIPE_LIVE_SECRET_KEY=
STRIPE_CONNECT_LIVE_WEBHOOK_SECRET=
```

For test Checkout set `STRIPE_CHECKOUT_MODE=test` and
`STRIPE_SANDBOX_ENABLED=true` in a **nonproduction** backend with a *separate*
test/sandbox Stripe platform and connected seller. For live Checkout all of
`APP_ENV=production`, `STRIPE_CHECKOUT_MODE=live`, and
`STRIPE_LIVE_CHECKOUT_APPROVED=YES` are required along with separate live
credentials and signed Connect webhook. Never publish secrets in frontend,
GitHub, screenshots or chat. Production mode stays disabled until all checks
below pass.

## Mandatory checks before live payments

- [ ] Decide seller Dashboard type, fee payer, disputes/loss liability, and
      verify the named merchant and bank payout recipient.
- [ ] Implement **organizer self-onboarding** with verified Connect ownership
      (currently account IDs are provisioned only through a manual process).
- [ ] Counsel review seller contract, refunds, Czech/EU consumer rights, tax
      documents, chargeback rules and data retention; publish contract and
      collect actual organizer sign-offs.
- [ ] Apply migration to a **disposable PostgreSQL staging** copy after
      backup/restore rehearsal. Test event-row concurrency (last seat), unique
      indexes, immutable finance ledger, race and crash recovery.
- [ ] Run real sandbox Checkout with a test connected seller: successful and
      abandoned payments, 3DS, delayed success, duplicate/out-of-order events,
      expired hold, edited price, cancelled event, revoked sessions and bans.
- [ ] Configure signed test/live Connect webhooks and independent provider
      monitoring/alerts for late paid, misrouted, unmatched and disputed charges.
- [ ] Implement **dispute** handlers and scheduled reconciliation of Stripe
      balance transactions, fees, refunds and actual organizer payouts. Current
      code does **not** calculate fees, reconcile payouts or auto-resolve
      chargebacks. No guessed VAT or tax invoices are issued.
- [ ] Finish support and operations runbooks for refund/manual exceptions,
      finance MFA/tenant access checks, customer support, seller cancellation,
      owner code review, and a staged release/rollback procedure.

## Test coverage and limits

Offline tests cover price precision, fee absence, signing and livemode guard,
account readiness, metadata and refund reconciliation. A disposable SQLite
HTTP test covers checkout → verified webhook → one paid QR and ledger entry →
duplicate webhook → full refund → revoked QR, plus late payment and fraudulent
metadata. SQLite does *not* validate PostgreSQL row locking. No live Stripe
charges, purchases or bank transfers were performed.

Official docs: [Direct charges](https://docs.stripe.com/connect/direct-charges),
[Checkout fulfilment](https://docs.stripe.com/checkout/fulfillment),
[Connect integration recommendations](https://docs.stripe.com/connect/integration-recommendations).
