# Amber Events — controlled paid-ticket pilot (draft, 3 December 2026)

**Release status: NOT AUTHORIZED FOR LIVE CHARGES.** This is a staged implementation and operator checklist, not evidence that the seller is verified. Stripe live Accounts v2 merchant listing returned zero connected merchants during this review. No live payment or onboarding was created.

## Scope and suggested initial limits

One non-collaborative event belonging to the actual verified Amber legal seller. Use the actual organizer account ID, event ID, verified Czech IČO/legal name and the exact live connected Stripe account; never authorize using brand text or slug. Prefer an invitation-only event. Suggested limits (operator and seller to confirm): CZK only; max 500 CZK per ticket, 20 lifetime checkout attempts, 10,000 CZK aggregate lifetime attempted principal. Failed, expired and refunded attempts remain in the budget. This is intentionally conservative; do not reset counters just to permit more sales. Use one fresh event and approve a defined closing instant.

## Activation prerequisites

- [ ] Merge/review #309, #312 and this stacked PR; port safely to current production API and frontend (do not overwrite newer features). #310/#311 remain separate; no paid collaborations for first pilot.
- [ ] Confirm legal seller's actual IČO, name, registered address, complaint email, authority and payout beneficiary. Verify Stripe live full Dashboard account, fees/losses/requirements collector Stripe, active charges and payouts; no platform application fee, transfers or custody. Verify platform agreement and actual Radar/pricing settings. Friends are not an exemption from checks.
- [ ] Obtain actual organizer acceptance of published reviewed agreement with owner MFA; set STRIPE_LIVE_CONTRACT_VERSION to approved exact version. Publish approved consumer conditions, price, cancellation/refund rules, seller contact, privacy disclosures, and statutory order button wording. Verify Czech receipt/tax process; current payment PDFs are confirmations, not guaranteed tax documents.
- [ ] Confirm production collaboration schema and block adding/reassigning collaborators or changing seller on events with any Stripe financial history; test concurrent ownership/collaboration mutations with payment creation. Never migrate isolated QA relaxations, data or credentials to prod.
- [ ] Run automated CI, disposable PostgreSQL migrations/restore, simultaneous last-seat tests; real Sandbox charge, duplicate webhook, abandoned session, 3DS, partial/full refund and dispute; confirm zero platform fee and exact seller identity. Verify failed/late payments cannot issue incorrect QR.
- [ ] Connect signed live webhooks with separate live keys stored in Railway secrets, verify delivery and monitor errors. Confirm receipt/ledger, payout and refund reconciliation. Seller maintains sufficient funds and designated operational contact. No real card payment until these checks pass.
- [ ] Confirm rollback and stop procedure, log alerts and named operators. Review already-open Checkout sessions with Stripe; disabling new sales does not invalidate already-issued secrets/sessions.

## Configuration (do not enter placeholder values into production)

Existing STRIPE_CHECKOUT_MODE=live and STRIPE_LIVE_CHECKOUT_APPROVED=YES are needed for live operation including webhooks. Keep test/live secrets and webhook signing secrets separate. New gate defaults closed:

- STRIPE_PILOT_NEW_SALES=YES (only after approvals)
- STRIPE_PILOT_ONBOARDING=YES (separate authorization for the verified Amber owner to provision its own account; can be used while new sales are NO; turn off after provisioning and pin the resulting connected account). Live provider mode still needs explicit operations approval. Keep the pinned owner/legal identity/account for refunds and reporting after new sales stop.
- STRIPE_PILOT_EVENT_ID, STRIPE_PILOT_OWNER_ID, STRIPE_PILOT_CONNECTED_ACCOUNT
- STRIPE_PILOT_SELLER_ICO, STRIPE_PILOT_SELLER_NAME, STRIPE_PILOT_SELLER_ADDRESS, STRIPE_PILOT_CLAIMS_EMAIL
- STRIPE_PILOT_MAX_TICKET_MINOR=50000, STRIPE_PILOT_MAX_ATTEMPTS=20, STRIPE_PILOT_MAX_TOTAL_MINOR=1000000 (proposed example)
- STRIPE_PILOT_CLOSES_AT=<explicit ISO timestamp including timezone>

All values are deliberately absent until actual identity and event are verified. No auto activation, no live defaults. Keep new sales disabled while deploying and smoke checking.

## Operations during pilot

At each sale and daily, compare Stripe account/event metadata and ticket totals, verify paid QR, seller net/fees and refunds, check open/needs_review attempts. Use seller-MFA read-only finance reconciliation or the opt-in scheduled worker described below. Organizers directly fund refunds, disputes and reserves. Any mismatched ledger, payout issue, suspicious access or unexpected fee stops new sales. For urgent stop set STRIPE_PILOT_NEW_SALES=NO and deploy the API; wait for success and check the endpoint. Keep live provider mode/credentials/webhook endpoint active for outstanding payments and refunds. Existing sessions can still complete; seller/operator must inspect/expire eligible sessions through Stripe as appropriate. Do not delete records, disable webhooks or silently revoke paid tickets. Rollback must preserve payment compatibility and refund processing.

Expand only after signed acceptance report and accounting/security review; no automatic enablement for other Amber events or sellers.


## Payout substitution controls (security gate)

- Independently verify the seller's legal identity and payout beneficiary using the seller's Stripe Dashboard and trusted bank evidence. Do not rely on email/chat requests, last four digits, the organizer's name in TicketTreat, or screenshots alone.
- With sales disabled, retrieve the **single** approved CZK bank destination through the platform's authenticated Stripe API, then compute SHA-256 of the ASCII string `connected_account|bank_id|fingerprint|CZ|czk`. Put only the digest in STRIPE_PILOT_PAYOUT_SHA256. Never send bank identifiers, fingerprints or keys in chat, logs, or GitHub.
- The independent global admin must complete the MFA-protected pilot-seller-review with sales paused. The digest is stored with the review. A change to deployment configuration alone cannot approve a replacement. Stripe account capability, destination and local review are rechecked on live checkout.
- Subscribe the live Connect webhook to account.external_account.created/updated/deleted and account.application.deauthorized, as well as checkout/refund/dispute events. A signed bank change revokes the local verification and requires another review. Deduplicated security events are recorded without bank data.
- If the full Dashboard account or restricted API key cannot expose the destination fields needed for independent validation, **do not launch**. Confirm exact visibility in the real seller account. Do not weaken the check or substitute manual assertions.
- Keep existing charges/refunds/webhooks operational after a sales stop. Stripe controls payouts already in flight; this platform cannot guarantee that a payout inside Stripe will be stopped or reversed. Inspect/expire previously created sessions in Stripe, secure seller's Stripe account with strong MFA and review payout-change alerts.
- Never store full account/routing numbers or accept a bank-change request through TicketTreat support. Use the independent review process with out-of-band seller contact.


## Scheduled read-only reconciliation

Set STRIPE_PILOT_RECONCILIATION_ENABLED=YES only after independently pinning the real seller and provider configuration. Every six hours the worker reads the current and previous Prague calendar month in CZK; checks every 15 minutes whether work is due. PostgreSQL advisory lock and persisted runs prevent duplicate automatic reads across replicas. No separate Railway service needed. It uses existing immutable evidence and run tables, not ticket fulfillment, refunds or tax calculation. Failed or incomplete reads and mismatches are logged for human review; no automatic money movement or ticket changes. After the pilot keep existing Stripe webhooks active. For older months use the manual statement refresh; the worker does not claim complete lifetime reconciliation. Confirm logs and ledger totals on the sandbox before enabling live read automation.


## Apple Pay and Google Pay readiness (required for full wallet release)

- Checkout uses Stripe's embedded page and existing seller-scoped direct charges. Do not collect card or wallet credentials in TicketTreat.
- Only checkout routes allow the Payment Request browser permission for self and the trusted Stripe JS origin; other routes deny it. Verify the actual response headers, SDK iframe behavior and supported devices.
- Register the canonical HTTPS domain on the **connected seller account** through Stripe's Payment Method Domains API using the platform key and the seller's Stripe-Account header. Register the isolated QA hostname in test mode too; do not activate unverified hosts. See https://docs.stripe.com/payments/payment-methods/pmd-registration?dashboard-or-api=api.
- The finance-only GET /demo/manage/finance/stripe-wallet-readiness reads eligibility for the authenticated seller; it never creates or modifies a domain. Set STRIPE_TEST_WALLET_DOMAIN only to the actual isolated HTTPS QA hostname. Verify registered, enabled, apple_pay and google_pay in the correct mode; active domain status alone does not prove a wallet is enabled in the Stripe payment method configuration.
- Test real sandbox wallet purchases on supported iOS/Safari and Android/Chrome with configured wallets, verify connected-account charge, exact CZK amount, QR issuance, duplicate webhook, refund and financial evidence. No live charge before approvals; wallet failures must not be presented as verified support.
