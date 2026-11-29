# TicketTreat — finance and accounting status (29 November 2026)

**Production payment switch remains OFF. Legal documents are drafts for the cofounder's review.**

## Implemented locally, pending staging migration

- Merchant-owned Stripe Connect direct charges, 0% TicketTreat commission, embedded checkout and organizer account management.
- Paid QR only after signed and independently verified webhook; duplicate events do not issue duplicate tickets.
- Charge refund deltas and dispute escalation. A dispute suspends admission and enters organizer review without fabricating a refund.
- MFA-gated organizer-only finance module and CSV exports, audit log, versioned electronic contract acceptance.
- Organizer-entered expense rows and immutable reversal entries, grouped by event/category; these costs are NOT automatically tax-deductible.
- Monthly read-only Stripe Connect statement import (`POST /demo/manage/finance/stripe-statement/refresh`) scoped to the authenticated merchant account, with 5-page/500-transaction cap, provider mode/currency/amount validation, immutable transaction evidence and an append-only run history.
- Stripe payout status view, separating `paid`, `pending/in_transit`, `failed/canceled`. Stripe's `paid` status is not independently verified bank credit. No API method changes payout destinations, initiates transfers or mutates payments.
- Provisional income/cost report (`GET /demo/manage/finance/accounting`): returns **unknown**, not a false profit, if gross charges and refunds cannot be matched to a complete provider statement. Never assumes VAT rates or income tax.
- Combined MFA-protected evidence CSV (`POST /demo/manage/finance/accounting/export`) marks Stripe balance transactions, verified ticket-webhook sales/refunds and owner-entered expenses as **separate overlapping sources**. Do not sum all rows together.
- **Generated non-tax PDF documents:** signed paid/refund webhooks create separate immutable organizer-issued payment/refund confirmations only when seller legal identity is verified. Issued bytes, original snapshot, SHA-256 and owner-scoped source uniqueness are kept in private PostgreSQL storage; buyer can download **only their own** paid confirmation, while the seller can retrieve their own archive after finance unlock. Sandbox receipts are visibly marked test-only. This is not a VAT invoice generator.
- **MFA monthly accountant PDF:** explicit snapshot of known sales, refunds, provider fees and payout states, self-reported expenses and provisional result (unknown when unmatched). Original PDF bytes never change; a new source snapshot creates a new numbered document.
- Czech drafts for colleague/counsel review only: `PAID_TICKETS_CONSUMER_TERMS_CS_DRAFT.md` and `ORGANIZER_PAYMENT_AGREEMENT_CS_DRAFT.md`. They are **not** automatically published to the live website or made available for signing.
- Full sandbox and document matrix: `FINANCIAL_DOCUMENT_TEST_READINESS_20261129.md`.
- Read-only staging launch gate: `scripts/preflight_test_payments.py` checks
  test-only Stripe flags/credential *presence*, isolated frontend origin,
  reviewed migration digests and immutable DB triggers, plus the test seller's
  current provider readiness (with `--check-db --check-provider`). It never
  processes money, writes to the database or reports a test payment as passed.

## Operational verification required before live

1. Configure independent Stripe sandbox and merchant; grant least-privilege restricted key access to balance transactions, payout reads, Connect accounts, Checkout and signed webhooks. No secrets in repository or browser.
2. Create isolated PostgreSQL staging and restore an actual disposable database backup. Apply migrations including `20261129_zz_stripe_provider_statement.sql`. Confirm append-only trigger, tenant separation, serializable evidence insert and event-capacity concurrency.
3. Exercise end-to-end test payments and 3-D Secure, delayed payments, full/partial refunds, disputes, payout changes and webhook replay. Verify Stripe balance statement figures against dashboard exports for both CZK and EUR; test a seller who also uses Stripe outside TicketTreat.
4. Implement a reliable *scheduled* reconciliation runner with alerting, retries and a cursor; on-demand MFA import is implemented, recurring automatic imports are **not** yet enabled.
5. Resolve source-level matching for Stripe seller accounts used outside TicketTreat, unsettled payout exceptions, FX conversion, month boundaries, and dispute fees. Never silently label balance outflow as bank payment.
6. Obtain the legal operator's verified identity and organizer contracts, buyer data, tax classification and VAT registrations. Issued *tax invoices, advance tax documents and corrections* remain gated; their statutory workflows are **not** the same as the now-implemented non-tax payment/report PDFs. The `tt_finance_document_payloads` archive stores immutable PDFs in addition to the original `tt_finance_documents` metadata. The PDF storage must be backed up and restored reliably.
7. Confirm retention under the applicable legal and accounting regime; Czech VAT tax documents generally require ten years' retention (§35 of Act 235/2004 Sb.) and their origin, readability and integrity must be maintained. See https://e-sbirka.gov.cz/sb/2004/235.
8. Czech EET was abolished 1 January 2023; **do not** claim the platform submits fiscalized card receipts to EET. Provide receipts and tax documents where required under currently applicable law. See https://financnisprava.gov.cz/cs/financni-sprava/media-a-verejnost/tiskove-zpravy-gfr/tiskove-zpravy-2022/zruseni-elektronicke-evidence-trzeb-od.
9. Only after security/operational release checks, seller KYC, Radar availability verification, accounting sign-off and attorney review, consider staged production activation; keep `STRIPE_CHECKOUT_MODE=disabled` and `STRIPE_LIVE_CHECKOUT_APPROVED=NO` before then.

## Important distinctions

| Record | Meaning | Official tax invoice? |
| --- | --- | --- |
| Stripe balance transaction | Provider's movement and processing-fee evidence | No |
| Stripe payout status | Provider's payout state; bank confirmation remains separate | No |
| TicketTreat payment ledger | Signed-webhook-confirmed booking/refund evidence | No |
| Organizer expense | Organizer's own assertion, reversible by linked correction | No |
| Tax document after verified issuance | Must have seller identity, applicable statutory fields and retention | Only after reviewed implementation |

**Never interpret "net after fees" as after VAT or income tax.** Tax rates depend on the actual organizer and event. Amounts in this module are integer minor currency units to avoid rounding mistakes.
