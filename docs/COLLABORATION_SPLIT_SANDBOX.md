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

## Live financial implementation: decisions and release gates

**Do not turn this sandbox into a live payout path just by adding an API key.** Confirm in writing:

1. **Merchant of record and legal responsibilities.** The current TicketTreat model sends payments directly to independent organizers, with no TicketTreat commission. A *single customer payment* split to multiple Stripe recipients ordinarily uses **Stripe Connect separate charges and transfers**. That is a platform charge; TicketTreat would bear platform-level payment, dispute, refund, tax, fee and negative-balance liabilities. This differs materially from independent organizer-direct payments. If the organizations require each to be merchant of record, use distinct charges/orders and explicit customer disclosure instead; that is not one split charge.
2. **Stripe Connect onboarding.** Each organizer must pass provider verification; new accounts use Accounts v2 recipient configuration and must have active `configuration.recipient.capabilities.stripe_balance.stripe_transfers.status` before transfer. Use Stripe-managed onboarding, account management and notification banner. No bank account or tax-document storage in TicketTreat.
3. **Accounting and split freeze.** Persist a write-once immutable allocation snapshot for each charged order with event ID, customer-visible legal sellers, approved split version, currency, gross minor units, Stripe fee and allocation amounts, charge/transfer IDs, idempotency keys, provider webhook event IDs, refund/dispute state and reconciliation status. Never recalculate historical transfers from current split percentages.
4. **Webhooks and idempotency.** Verify Stripe signatures; implement and replay-test `checkout.session.completed`, `checkout.session.async_payment_succeeded`, `checkout.session.async_payment_failed`, refunds, disputes, and transfer reversal events. Grant a ticket only after payment succeeds, exactly once. Payment processing must not depend on the success page.
5. **Fee/refund policies.** Settle who pays Stripe fees, partial refunds, reversals, chargebacks, lost transfer balances and currency rounding. If no commission, verify that the transferred net total and platform-borne Stripe fees match the business agreement. Separate charges/transfers do **not** use `application_fee_amount`.
6. **Security.** Store distinct restricted Stripe keys in a secret manager, separated by sandbox and production; no keys in Git or frontend. Enforce server-side limits, lock rows, capability checks on each transfer, signed webhook verification, least-privilege access and alerting. Full negative-balance, dispute and KYC readiness needs review before live payouts.
7. **Staged proof.** Separate Stripe sandbox with test connected accounts; multi-organization checkout, asynchronous success/failure, refund/partial refund, dispute, replays, changed split, collaborator revocation and support workflows. Operational backup, recoverable migration, production reconciliation and owner security review required.

Only after these gates, create a separate production-reviewed PR, enable an explicitly guarded provider integration, and deploy to production in a scheduled rollout. Until then, paid events with collaboration remain blocked from purchase.
