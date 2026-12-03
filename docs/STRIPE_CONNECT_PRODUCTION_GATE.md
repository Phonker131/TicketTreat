# TicketTreat — Stripe Connect production gate (29 Nov 2026)

**Status: embedded payment and organizer Connect dashboard code implemented for review;
payments OFF. NOT RELEASED OR LIVE-READY.**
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
- Model A (3 December 2026): only Full Stripe Dashboard merchants, with Stripe-managed fees and losses verified from current Accounts v2 `defaults.responsibilities`. Express and application-owned or unconfirmed risk are blocked. The organizer completes Stripe KYC; no platform custody or automatic inter-organizer transfers. For collaborations one lead seller receives direct charges and partners settle externally; paid collaborative checkout remains gated until integration and acceptance.

## Implemented in this branch

1. Forward-only SQL migration and ORM for immutable Checkout attempts with
   frozen seller/price/currency, event-row-serialized 35-minute holds, unique
   Checkout sessions and PaymentIntents, and deduplicated webhook receipts.
2. Authenticated, CSRF-gated purchase route derives all sensitive payment
   fields from the database, checks event visibility/invitation, remaining
   capacity, booking cutoff, organizer finance verification, accepted published
   contract and real Stripe account readiness. Browser retries reuse one
   idempotent attempt. Clients cannot set amount, merchant or redirect URL.
3. Direct seller-owned **embedded Checkout on TicketTreat**; no `application_fee_amount`
   or platform custody. Each guest receives only a short-lived Stripe Checkout
   client secret and the seller-scoped publishable key; neither is persisted
   in the checkout attempts table. Only signed Connect webhooks plus a separately retrieved *paid*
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
7. Frontend shows an on-site, PCI-scoped Stripe payment form only for enabled sellers;
   after completion it waits for verified webhook fulfilment. External Stripe JS
   is loaded from Stripe and granted specific CSP report-only origins.
8. MFA-unlocked finance owners can create scoped Connect Account Sessions and
   manage refunds, payments, disputes, reports, payouts, bank details and Stripe
   verification inside TicketTreat with Stripe's embedded UI. This grants **no**
   finance access to non-owner teammates or global administrators.
9. A new seller can initiate a Czech (`CZ`) Stripe merchant account from within
   TicketTreat using Accounts v2 with a saved immutable provisioning intent and
   Stripe idempotency. They select individual/company and Express/Full, supply
   a fresh MFA code, and complete KYC via Stripe's embedded onboarding.
   Self-serve onboarding is initially **CZ only**; other countries require an
   explicit expansion of tax identity and regional requirements.
10. The seller can request an MFA-protected provider capability refresh; the
    server checks the live v2 merchant card-payment and payout statuses and
    updates cached readiness flags. This deliberately does **not** self-approve
    local legal identity (`verified_at`).
11. Signed dispute webhook handling independently retrieves each dispute and
    charge under the merchant's Stripe account, suspends admission and queues
    manual review. Disputes never count as imaginary refunds or reissue tickets.
12. The finance area now shows a **monthly provisional accounting overview**:
    immutable Stripe sales/refunds, explicitly self-reported costs (and their
    reversals), and a read-only merchant-scoped Stripe balance transaction and
    payout-status statement. CSV evidence separates sources to prevent double
    booking. A result before tax is withheld unless a complete balance statement
    matches ledger sales/refunds. VAT is never fabricated. Historical statement
    runs and provider facts are append-only in PostgreSQL.

## Safe server configuration

```dotenv
APP_ENV=staging
STRIPE_CHECKOUT_MODE=disabled
STRIPE_SANDBOX_ENABLED=false
STRIPE_TEST_SECRET_KEY=
STRIPE_TEST_PUBLISHABLE_KEY=
STRIPE_CONNECT_TEST_WEBHOOK_SECRET=
STRIPE_PUBLIC_WEB_ORIGIN=https://tickettreat.eu
STRIPE_EMBEDDED_FINANCE_ENABLED=false

# Separate production controls; never switch on before independent approval.
STRIPE_LIVE_CHECKOUT_APPROVED=NO
STRIPE_LIVE_SECRET_KEY=
STRIPE_LIVE_PUBLISHABLE_KEY=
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

To exercise seller onboarding and embedded management, separately set
`STRIPE_EMBEDDED_FINANCE_ENABLED=true` in a nonproduction environment, with
matching restricted API permissions for Accounts v2 creation, Account Sessions
and Checkout. A successfully created Connect account remains **unverified** in
TicketTreat until its legal information, Stripe capabilities, and the current
published organizer contract acceptance are all validated. Platform keys stay
server-side; only `pk_*` and one-time Account Session secrets reach the browser.

## Mandatory checks before live payments

- [ ] Verify on the real test connected account that Stripe returns `dashboard=full`, `defaults.responsibilities.fees_collector=stripe`, `losses_collector=stripe`, active capabilities, correct account ID and explicit livemode. Test rejection of unknown and application-owned risk. Review actual platform Stripe agreement; the setting is not a waiver of all platform duties.
- [ ] Reconcile the Model A contract version, seller disclosure at checkout, separate partner contract and immutable allocation/settlement evidence. No payout/transfer job or platform escrow. New terms require real sign-offs; never publish a draft or bypass the gate in production.

- [x] Implement Full Dashboard, Stripe-billed fees, Stripe negative-balance liability and direct seller-owned charges in code;
      verify this pricing/liability model and seller country availability in
      Stripe before any live accounts are created.
- [x] Implement authenticated **self-onboarding** foundation (CZ) and embedded
      account management without exposing payout credentials to TicketTreat.
- [x] Implement a provider-verified manual Accounts v2 capability refresh;
      no browser-provided readiness or `verified_at` is accepted.
- [ ] Add recurring Connect capability-status webhooks or a scheduled refresh
      to quickly suspend sellers whose eligibility is subsequently revoked.
- [ ] Verify the named merchant and bank payout recipient; expand non-CZ seller
      country verification rules before offering signup outside Czechia.
- [ ] Enable and verify **Radar for Platforms** for the selected Stripe-managed
      negative-balance liability arrangement; test fraud and dispute handling.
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
- [x] Implement conservative Stripe dispute handling and bounded on-demand
      read-only reconciliation for fees, balance movements and payout statuses,
      with seller MFA, tenant isolation, immutable evidence and partial-page
      warnings. Does **not** automatically issue payouts or restore disputed QR.
- [ ] Add scheduled job (with retries, cursor recovery, alerting and PostgreSQL
      leader election) to run reconciliation automatically; current on-demand
      refresh requires a fresh MFA. The provider payout `paid` status is not
      independent evidence that the bank has credited the funds.
- [ ] Resolve source-level matching for sellers with non-TicketTreat Stripe
      sales, currency conversions, month-end differences and disputed fees;
      verify final payout statements and create an accountant-approved posting
      policy for Stripe fees and settled payouts. No guessed VAT invoices.
- [ ] Implement reviewed document issuance, PDF archive/storage and retention
      after the seller's actual tax identity, VAT registration and issuer
      authority have been verified by Czech legal/accounting counsel.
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

**Current sandbox caveat (29 Nov):** Offline Python unit suites and a Next.js
production build with an explicit placeholder backend URL completed in the
workspace. The new read-only provider-statement and payout APIs are covered by
mocked unit tests but have **not** been exercised against authenticated seller
Stripe data. No PostgreSQL staging migration has been tested. The new embedded
Checkout / Accounts v2 flows have not been exercised against
real test Stripe accounts. Do not turn on either live switch on that basis.

Official docs: [Direct charges](https://docs.stripe.com/connect/direct-charges),
[Checkout fulfilment](https://docs.stripe.com/checkout/fulfillment),
[Connect integration recommendations](https://docs.stripe.com/connect/integration-recommendations),
[Embedded components](https://docs.stripe.com/connect/supported-embedded-components),
[18 Nov 2026 Express v2 changes](https://docs.stripe.com/changelog/endive/2026-11-18/express-accounts-v2-stripe-owned-pricing-negative-balance-liability).


## Model A release verification — 3 December 2026

- Read-only Stripe sandbox Accounts v2 inspection: four merchant accounts, three with full Dashboard and Stripe-owned pricing/losses/requirements. Of these only one has both active card payments and payouts. The fourth is Express with application-owned pricing/losses; it is ineligible under Model A. No Stripe accounts were created or modified.
- Read-only live merchant list: zero connected accounts with merchant configuration. Production API also has no Stripe-named environment variables exposed in its variable-name inventory. Keep live disabled.
- A live checkout requires explicit `STRIPE_LIVE_CONTRACT_VERSION` set to the currently published, counsel-approved version. Check integrity of the published language versions; accept only owner-signed `web_mfa_ack` for the same version, never `qa_session_ack` or draft/future publication. Existing paid orders retain original obligations.
- New and resumed checkouts re-check provider account identity, full Dashboard, open state, matching explicit livemode, active card/payout capabilities and `defaults.responsibilities` (fees, losses, KYC collected by Stripe). Provider failures and malformed responses fail closed.
- Do not interpret sandbox preview inputs as verified revenue. The collaboration branch adds a pure net/shortfall calculator and exact-proposal confirmation; checkout for collaborative events remains disabled until verified ledger integration, actual electronic agreement signing and isolated end-to-end testing.
- CI is enabled on the review branch only. Require successful Python, PostgreSQL, frontend build and Chromium checks; rebase/port review changes onto the current production backend/frontend releases, resolve incompatible migrations and preserve free bookings. Do not copy QA relaxation or secrets into production. Verify real test payment/refund/dispute and zero platform application fee, including any Stripe Dashboard pricing rules, before enabling live checkout.
