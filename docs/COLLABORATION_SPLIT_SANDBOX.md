# Financial split sandbox — NOT a live payments integration

## Invariants implemented in `feature/collaboration-payments-test`

- An accepted event collaboration links two to five independent verified organizer identities. Neither the invitation nor acceptance authorizes financial payouts.
- A separate split proposal is necessary. For two organizers the suggested distribution is **50/50**; for three to five it is an equal basis-point distribution with deterministic remainder assignment.
- Each named organization must personally approve **the same immutable proposal version** with a privileged MFA-authenticated web session. Team members and global admins cannot approve instead of their organization's owner account.
- Changing the allocation creates a new proposal, discarding approvals from all previous versions. Any signer can reject a pending version. Approval is complete only after every signer has consented.
- The membership fingerprint includes each accepted invitation timestamp, preventing revoked and subsequently renewed partnerships from reusing prior approvals. If an organizer is banned, demoted, revoked, or replaced, old approvals cannot produce a current preview.
- All adjustments are written in PostgreSQL under a per-event lock and logged with the acting account. The proposed split sum must be exactly 10,000 basis points; rounding of a minor-unit amount is deterministic, and the sum of allocations equals the original amount.
- Existing paid reservations/tickets block a new allocation proposal. No endpoint reads guest data or credentials of another organizer.
- **There is no Stripe API call, payment link, checkout enablement, payout/transfer job, or feature flag that can activate money movement in this branch.** The authenticated `/collaboration-split/preview` endpoint only returns arithmetic. The existing paid-event blocks remain active.

### Data/API

- `backend/migrations/20261201_collaboration_split_sandbox.sql`: additive `tt_event_split_versions`, `tt_event_split_shares`, `tt_event_split_approvals`, and `tt_event_split_audit` tables. Requires `20261201_event_collaborations.sql` first.
- Authenticated organizer routes at `/demo/manage/events/{id}/collaboration-split`: `GET`, `POST` to propose custom shares, `POST /default`, `POST /approve`, `POST /reject`, and `POST /preview`.
- Public frontend access to the private negotiation page is linked only from the organizer dashboard: `/admin/collaborations/{eventId}/split` (CS/EN, clearly labelled *test*).
- Approval history is retained; no mutation or retroactive editing of approved split versions.

### Release boundary

Keep this sandbox separate from the production PR. The split API and UI are **not deployed** with the core collaboration feature. Test with disposable PostgreSQL first. Back up the DB before any future migration; for rollback, deploy previous code and leave additive data tables in place until retention is reviewed. Removing the test UI/API does not alter ticket issuance or existing reservations.

## Selected commercial model A — 3 December 2026

One lead organizer, identified as the sole ticket seller before purchase, receives a Direct Charge on its own verified Stripe account. TicketTreat's fee is 0%. No destination charge, separate charges and transfers, escrow, payout control, guarantee or transfer instruction from TicketTreat. Co-organizers agree their respective shares in an independent agreement; the platform provides calculations and evidence only.

- The lead organizer handles consumer obligations, refunds, disputes, Stripe fees, event safety, permits, tax documents, and adequate liquidity. Each partner remains responsible for its own services/tax obligations. The parties reimburse the lead for agreed costs/shortfalls, subject to mandatory law. The platform is not a party to the partnership's payment obligations.
- Only a full-dashboard seller whose actual Stripe account declares Stripe-owned losses and fees is eligible; payment account and contract status must be verified, not inferred from a requested provisioning setting. Existing paid collaboration block remains until an integrated release passes.
- All named parties approve the same version of the collaboration agreement, allocation percentages, costs, refund reserve and seller identity via own verified representative and fresh MFA; preserve body/digest, approvals and actual authority. Revocation or material change invalidates new-sale approval; previous transactions retain their original terms. No retroactive reassignment.
- Settlement: after the event, target initial provisional calculation within 72 hours (not a Stripe payout promise). Gross verified receipts less verified refunds, seller-paid provider fees, agreed attributable costs and documented reserve; do not deduct a payout again or count disputed charges twice. Negative net is a shortfall for the parties, not a platform debt. Round in minor units, retain immutable calculation versions and evidence; later fees/refunds/disputes produce adjustments. No sharing confidential buyer data unnecessarily.
- Partners independently approve and settle by bank transfer outside TicketTreat. Record optional mutually acknowledged settlement evidence, not a provider-confirmed payment, and avoid bank details in public or shared logs.
- Before enabling: integrated paid checkout with primary seller shown on event/checkout/receipt; signed agreement with identity and authority; freeze seller and terms per order; protect owner-only finances; define calculations on the agreed ledger; test actual sandbox purchase, concurrency, refunds/disputes after settlement, revisions/revocation, exports and recovery. Update terms/GDPR roles with counsel. No live payment or automated payout changes in this branch.

See [draft cooperation agreement](COLLABORATION_AGREEMENT_MODEL_A_CS_DRAFT.md). The former separate-charges/transfer option is not selected because it would increase platform financial exposure.
