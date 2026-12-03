# TicketTreat — frontend/design collaboration and rollback

**Updated 3 December 2026 from Railway source configuration.** This guide describes the current release workflow, not an automatic grant of GitHub permissions.

| Branch | Purpose | Deployment |
| --- | --- | --- |
| `release/frontend-production` | Reviewed frontend release | Live website and Mini App at https://tickettreat.eu; Railway waits for CI |
| `release/tickettreat-production` | Reviewed backend release | TicketTreat API, legacy Backend, Bot and backup worker |
| `dev/frontend-design` | Shared collaborator UI workspace | No direct live deployment |
| `main` | Historical default | Not deployed |
| `backup/production-2026-10-31-pre-collaboration` | Frozen source snapshot | Not deployed; never reset or delete |

The snapshot contains source code and migrations, not PostgreSQL rows, Railway variables, external storage or credentials. See [production operations](PRODUCTION_OPERATIONS.md) for database recovery.

## Everyday collaboration

1. Base new frontend work on the current frontend release. Preserve the shared design branch and colleague commits; synchronize deliberately without force pushes.
2. Ordinary presentation changes include components, CSS, public assets and UI copy. Test Czech/English, light/dark, mobile, tablet and desktop layouts.
3. Open a reviewed PR into `release/frontend-production`; server changes target `release/tickettreat-production`. For cross-layer changes coordinate both PRs and maintain compatibility during rollout.
4. Review CI (Python, PostgreSQL, Chromium, TypeScript/build, SEO and security checks where applicable), then merge. Verify Railway reports SUCCESS and inspect actual website behavior. A dev push alone does not change the live site.
5. Keep staging and payment QA isolated. Neither is permission to use production secrets or real user data.

## Restricted paths

Owner review is required for backend, migrations, bot, scripts, frontend API routes/gateway, session/identity/security code, dependencies, middleware, CI and CODEOWNERS. See [critical code areas](CRITICAL_CODE_AREAS.md) and [contributing rules](../CONTRIBUTING.md). Source comments and CODEOWNERS are not access controls by themselves. Verify actual GitHub rulesets; require PRs and passing checks, restrict force pushes/deletion on both production branches, and protect backup refs. The sole owner cannot approve their own PR; establish a trusted reviewer or documented emergency procedure rather than weakening checks.

## Rollback

Revert the offending PR on the relevant release branch, not the shared design branch. Restore only selected compatible files from a known-good source snapshot if needed, using a new reviewed PR. Verify migration/API compatibility and Railway readiness. Never force-push production or restore old database records simply to undo UI changes. For database recovery use the encrypted backup procedure and an isolated restore rehearsal. Do not expose secrets in public commits, issue comments, screenshots or logs.

## Branch retention

Preserve active Railway sources, open PR heads/bases, shared collaborator work, backup and incident/audit refs. Delete a completed feature branch only after verifying its current head matches the merged PR, changes are retained on the intended base, no open PR references it, and Railway does not use it.
