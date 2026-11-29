# Organizer multiple authenticators — review and release plan

**Status: proposed security-sensitive change. Not approved or deployed.**

## Scope

- Applies only when `role_for(account) == organizer`; global admins keep their original single-factor policy.
- Retains the existing `demo_mfa_factors` row and its encrypted secret, including existing accounts and sessions.
- Adds a separate encrypted TOTP seed per extra device (up to two additional devices, three total).
- To add a device, the signed-in owner needs an already MFA-elevated session, the account password and a fresh TOTP from an existing device. The newly issued secret must be confirmed within 10 minutes, in the same browser session. Pending keys do not authenticate.
- To remove a device, the owner supplies the password and a fresh TOTP from a **different** device. The final factor cannot be removed. If the legacy primary is removed, the oldest enabled extra device becomes the new primary so old login paths continue working.
- Successful addition/removal revokes **all** current MFA elevations for that account. Each device maintains its own used-code counter, so replaying a six-digit code is rejected. Audit records capture enrollments and removals without storing the secrets.
- New factors and their audit entries are included in account erasure.

## Release gates

1. Independent, authorised security review under `docs/CRITICAL_CODE_AREAS.md`, including negative tests and no role bypass.
2. PostgreSQL migration rehearsal on a production-equivalent *restored* backup. Check both forward migration and the recovery strategy. Never run the new migration on production without documented restore proof.
3. Green full backend PostgreSQL integration tests, frontend TypeScript build and browser E2E including two different authenticator devices. Tests have **not** been run against live credentials or production data.
4. Confirm safe production deployment sequencing: database migration before API code; API health and new endpoints before frontend; monitor MFA failures. Keep the feature hidden until the gate above is complete.
5. Manual smoke test on an authorised **non-admin** organizer account: add a named second key, use it to elevate a fresh session, reject reused code, remove either key with the other one, reject removal of the last key, and verify admin accounts cannot add a second key.

## Recovery and rollback

- Roll back new application code to its prior release if needed. Do **not** drop the new tables during rollback: doing so would destroy independently enrolled factors and audit history.
- The old single primary MFA record always remains populated; after promotion it contains the former extra device's key, so old code can still validate a TOTP without the new-device feature.
- Revoke sessions and investigate device-audit events if a key is suspected compromised. There is still no self-service 2FA reset or MFA bypass; manual identity verification remains required for total loss of factors.

## Account-sharing warning

Separate TOTP devices do not make separate TicketTreat identities. People sharing the same organizer username and password will still have a single account-level action history. Prefer existing organisation-team invitations when individual attribution or quick revocation of a staff account is required, especially before enabling payment features.
