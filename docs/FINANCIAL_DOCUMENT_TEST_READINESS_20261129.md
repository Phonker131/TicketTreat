# TicketTreat — financial document matrix and isolated test-payment gate

**29 Nov 2026. Code review branch only. Live payments must remain disabled.**

| Document | Trigger | Issuer / evidence | Implemented now | Legal status |
| --- | --- | --- | --- | --- |
| Payment confirmation PDF | Independently verified `checkout.session.*` paid event | Verified organizer identity + seller-scoped Stripe Session | Automatically archived, owner and buyer can download | **NOT** a VAT invoice; TEST watermark in sandbox |
| Refund confirmation PDF | Verified cumulative `charge.refunded` delta | Verified connected seller charge | Automatically archived, owner can download | Not a corrective VAT document |
| Monthly accounting packet PDF | Organizer MFA action | Webhook sales/refunds + self-reported costs + latest provider statement | Snapshot in immutable PDF archive | Internal report, not financial statements/tax return |
| Complete accounting CSV | Organizer MFA action | Separately tagged overlapping evidence | Available | Not an invoice; never sum all origins |
| Expense register CSV | Organizer MFA action | Organizer-entered expense and reversal | Available | Not proof of supplier invoice or tax deductibility |
| Stripe provider statement | Owner-scoped read-only refresh | Stripe balance transactions and payout statuses | Available | Stripe `paid` payout is not bank confirmation |
| Tax invoice / advance tax document / corrective tax document | Legally required taxable event, buyer and issuer data, verified VAT | Organizer or authorized issuer | **GATED, not issued** | Requires accountant/counsel-approved workflow |
| Supplier invoice / source expense attachment | Original document from supplier | Uploaded original and provenance | **Not implemented** | Cannot be fabricated from a self-reported expense |
| Organizer agreement acceptance | Published, counsel-approved version + MFA | Organizer signatory | Versioned foundation present; legal drafts not published | Not qualified eIDAS signature |

## Before first Stripe sandbox payment

1. Complete backend/finance/doc migrations on a **disposable PostgreSQL staging DB** and test restore from backup. Confirm `tt_finance_document_payloads` and append-only triggers; retain PDF bytes in backups. Avoid running migrations against the production DB.
2. Configure staging `APP_ENV=staging`, `STRIPE_CHECKOUT_MODE=test`, `STRIPE_SANDBOX_ENABLED=true`, `STRIPE_EMBEDDED_FINANCE_ENABLED=true` and valid `STRIPE_PUBLIC_WEB_ORIGIN=https://<staging-front-end>`; keep `STRIPE_LIVE_CHECKOUT_APPROVED=NO` and live keys unset. The current staging project is backend+Postgres and has **no Stripe settings**; provision only isolated test credentials after checking deployment accounts.
3. Use a separate Stripe sandbox (preferred), not a live account. In a secrets vault set `STRIPE_TEST_SECRET_KEY` (prefer restricted key), `STRIPE_TEST_PUBLISHABLE_KEY`, `STRIPE_CONNECT_TEST_WEBHOOK_SECRET`. Never put values in the repository or screenshots. Onboard a **test Czech seller** with the required v2 merchant/card payment capabilities, dashboard access, payouts and valid test bank details.
4. Set the test seller's verified registered legal identity in finance (IČO checksum is not an identity-registry check) and after independent admin validation set `verified_at`; verify current Stripe v2 capabilities. Do not allow the buyer or organizer to set verification flags.
5. Publish a clearly identified **staging-only TEST agreement** and accept it under owner MFA for the test account. Production publication still requires lawyer and colleague approval. The checkout gate intentionally refuses to open without seller verification, Stripe readiness and a published accepted agreement.
6. Create a published test event with price in CZK, sufficiently far ahead, a test purchaser and available capacity; use the embedded Checkout page. Verify source with a signed webhook, not redirect.
7. Exercise: successful card payment, repeat webhook, async paid, decline, 3-D Secure, session expiration, late successful payment, full and partial refunds, charge dispute, seller outside-TicketTreat sales, fee/payout statement differences, document access by wrong owner/guest, PDF SHA-256 tampering and concurrent seat reservation. Use Stripe's documented sandbox test instruments.
8. Confirm files: one signed paid event => one sale, one ticket and one non-tax payment PDF; one verified refund delta => one refund ledger entry and PDF, replay => no second record; a monthly accounting packet does not claim VAT or profit if provider reconciliation is incomplete.
9. Require accountant validation before enabling real tax invoices: issuer address and identities, buyer data requirements, DUZP/service date, exact VAT place/rate/exemptions, invoice sequence/corrections, evidence retention, documentary delegation and delivery. Czech VAT Act §§ 28–35 governs tax document requirements (https://e-sbirka.gov.cz/sb/2004/235).

## Repeatable staging preflight (no writes)

Before submitting any Stripe test card details, run the new read-only gate
**inside the isolated staging backend runtime** after deploying the reviewed
finance branch and its migrations:

```bash
python scripts/preflight_test_payments.py --check-db --check-provider
```

This requires `STRIPE_TEST_MERCHANT_ACCOUNT_ID=acct_...` for the *test*
merchant, the staging-only Stripe test keys, isolated HTTPS frontend origin,
signed Connect test webhook secret and PostgreSQL `DATABASE_URL` already in the
runtime environment. It checks that `APP_ENV=staging`, all payment switches are
test-only, no live secrets are installed, the financial migration checksums
match, the immutable/ownership triggers are enabled and Stripe reports the
merchant's card payments and payouts capabilities active. The provider call is
GET-only; the database audit executes only SELECT statements. Its JSON output
contains only fixed status/reason codes, never any credentials or row data.

The command exits `2` for a failed or skipped automated check; a plain run
without flags validates configuration but **does not pass** DB/provider checks.
Even a fully passing automated report explicitly records
`test_payment_end_to_end_passed=false`: it cannot prove an actual restore,
frontend routing, contract acceptance, 3-D Secure, signed webhook delivery,
ticket issuance or refund. Record those results separately in the manual
checklist above. Never use this command's passing status as approval for live
payments.

On 29 Nov 2026 the existing Railway staging workspace had **zero backups**.
Attempting a manual backup returned the plan restriction “Manual backups and
backup schedules are only available for Pro workspaces”. Before migration,
choose a verified, recoverable alternative or use a truly disposable database;
do not overwrite the existing shared staging PostgreSQL data just to run this
check. The connected Stripe tool currently exposes only the **livemode**
`tickettreat.eu` account; it is not a replacement for an isolated Stripe
sandbox/test merchant.

## Important operational limitation

This branch provides the technical prerequisites and offline tests. No real Stripe test transaction, 3DS redirect, webhook delivery, PostgreSQL concurrency or bank-statement verification can be claimed until staging has sandbox keys, migrated database and a reachable test frontend. Until those external checks are observed, status is **READY FOR STAGING CONFIGURATION**, not **TEST PAYMENT PASSED**.

For contract review: [draft consumer terms](PAID_TICKETS_CONSUMER_TERMS_CS_DRAFT.md), [draft organizer agreement](ORGANIZER_PAYMENT_AGREEMENT_CS_DRAFT.md).
