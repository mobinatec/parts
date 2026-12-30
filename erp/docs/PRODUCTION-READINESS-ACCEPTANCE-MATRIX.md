# ERP Production Readiness & Acceptance Matrix

Status date: 2026-12-30. This is the delivery control document. A green build, deployed container, or HTTP 200 is not evidence that a business workflow is complete. Statuses describe code evidence reviewed in the repository; production behavior remains UNVERIFIED unless an explicit controlled test is recorded.

## Status vocabulary
- Implemented (code): implementation exists; this does not imply production acceptance.
- Partial: a subset exists, with material workflow gaps.
- Missing: no complete implementation was found.
- Blocked: cannot be safely enabled until an external prerequisite is met.
- Unverified: requires a live controlled test and evidence.

## Release gates
| Gate | Acceptance evidence | Current status |
|---|---|---|
| Origin TLS | SNI certificate SAN matches all three ERP hostnames from origin; Nginx config and public smoke tests pass | Verified 2026-12-30: all three origin certificates have matching SANs; Nginx reload is allowed to settle before SNI checks; all three HTTPS smoke tests passed |
| Identity integration | Existing Statour users sign in without duplicate manual accounts; membership/roles provisioned and revoked; refresh/logout tested | Partial / isolated IAM: Keycloak realm and dedicated platform-admin account are live; credentials remain in root-only .env and require rotation after first login; existing Parts-user SSO federation, first-user login acceptance, refresh/logout and offboarding remain unverified |
| Parts data sync | Customer, seller, product/SKU, order and payment snapshots imported idempotently; mappings, retries and reconciliation proven | Partial / staging enabled: active Statour tenant was resolved from the isolated Core registry; 15-minute read-only Parts snapshot staging is enabled; source record counts, cursor progression, backfill, deletion semantics and operator reconciliation still require acceptance |
| Operational workflow | Tenant-scoped work queue, role-based assignment/transitions, SLA escalation, audit events and idempotent Parts commerce handoff | Implemented in code / live delivery and user acceptance unverified |
| Inventory authority | ERP reservation is atomic/idempotent; Parts checkout honors it; cancel/ship round-trip; return round-trip; no dual stock writer | Partial / feature-flagged: active Statour tenant and empty MAIN warehouse are provisioned; Parts cancellation/release and paid-order fulfillment saga is merged and Parts backend deployed; stale stock-projection versions are acknowledged safely; reservation and stock projection flags remain disabled; no stock was fabricated and SKU mapping/round-trip acceptance is pending |
| Finance posting | Payment, fulfillment, refund and settlement reconcile to balanced journals and source IDs | Partial / configured, not reconciled: customer/supplier Finance partner registry is merged; shared HMAC keys and tenant IDs match in production; Parts finance outbox endpoints are configured and Parts backend is healthy; signed event delivery, journal posting and source-to-ledger reconciliation remain unverified |
| Calendar | One local component supports Jalali/Gregorian date and month; range/date-time, persisted preference and full edge matrix remain | Partial |
| HR/payroll | Attendance, leave, overtime, statutory rules, approved payroll, payslip and accounting posting tested against approved policies | Partial |
| Security/tenant isolation | Cross-tenant API/UI tests, resource-level authorization, secret rotation and session lifecycle tests pass | Partial / unverified |
| Recovery/operations | Automated DB backups, restore drill, queue/DLQ operations, metrics, alerting and rollback evidence | Unverified / partial |
| End-to-end | Repeatable production-like test from Parts order through reserve, fulfillment, payment/refund and ledger reconciliation | Missing |

## Workstream A — Parts ↔ ERP integration

### A1. Identity and tenant
- [ ] Define canonical identity authority and migration of existing Statour accounts.
- [x] Provision a dedicated ERP platform-admin account in the Statour realm on deployment; generated credentials remain in root-only .env and must be rotated after first login.
- [ ] Implement OIDC federation/SSO or controlled identity provisioning; prohibit manual subject copying as normal onboarding.
- [x] Platform-admin can list tenant memberships, grant/update roles and revoke membership with audit references.
- [ ] Synchronize tenant membership, roles, suspension and offboarding with the authoritative identity source.
- [ ] Implement refresh-token/session renewal and reliable logout.
- [ ] Enforce resource-level authorization consistently; test cross-tenant access denial.

Acceptance: one existing Statour account signs into ERP; tenant membership appears from its authoritative source; role changes/offboarding take effect; refresh/logout work; cross-tenant API tests deny access.

### A2. Master data
- [ ] Versioned, paginated sync for customers, sellers/stores, products and SKU mappings.
- [x] Stable external IDs and audited, tenant-scoped mapping registry with conflict detection; no name-based silent matching.
- [x] Platform API exposes Parts integration readiness booleans, mapping list/upsert/deactivation, and sync-run/checkpoint read models without revealing secrets.
- [x] Add an admin-triggered signed snapshot importer for customers, sellers, suppliers, products, orders and payments; persist source records idempotently in a staging registry and expose them in the Integration Center.
- [ ] Cursor/checkpoint sync, deletion/deactivation semantics and backfill.
- [x] Core stores per-tenant/resource sync cursors and run summaries; platform API exposes them for an Integration Center.
- [x] Add Integration Center controls for per-resource snapshot import, cursor/status visibility, staged-record review and mapping lifecycle.
- [x] Add an operator-triggered product apply action that creates or matches a piece-based ERP inventory item by tenant + SKU, then stores an audited external-ID mapping; updates require the exact mapped item ID.
- [x] Add idempotent snapshot upsert, per-resource cursor, explicit full-rescan option for source updates, tenant guard, run history and mapping-state synchronization tests.
- [x] Enable the 15-minute read-only snapshot staging scheduler when an active Statour tenant is configured; production staging counts still require verification.
- [ ] Add source deletion/deactivation detection and domain-specific application of staged records after mapping.

Acceptance: sandbox snapshot imported twice without duplicates; changed/deactivated source records reconcile; unmapped records are visible and actionable.

### A3. Orders and fulfillment
- [ ] Consume order-created/paid/cancelled events with immutable order and line IDs.
- [ ] Validate tenant, warehouse, SKU mapping and quantity before reservation.
- [x] Atomic reservation with unique idempotency key, stock-balance locking and concurrency protection (ERP code; production proof pending).
- [x] Parts outbox sends signed reservation commands; payment initiation is gated until every reservation is acknowledged.
- [x] Cancellation releases an active reservation; shipment converts reservation to one issue movement, with idempotent retries and dependency ordering.
- [ ] Return reservation outcome and available-to-sell projection to Parts.
- [ ] Returns enter inspection; only accepted returns become sellable.
- [ ] Outage policy prevents unreserved oversell; no silent fallback to stale stock.

Acceptance: concurrent checkout cannot reserve more than available; duplicate event does not double reserve; cancel/fulfill/return round-trip reconciles by order line.

### A4. Finance events
- [ ] Verify HMAC signature, timestamp window, tenant and event schema on every ingress.
- [ ] Persist inbox receipt before processing; unique event ID; retries and dead-letter/review state.
- [ ] Payment event posts correct advance/clearing journal (not premature revenue).
- [ ] Fulfillment event posts contract-version-based seller payable/platform revenue.
- [ ] Refund before/after fulfillment follows separate reversal and approval rules.
- [ ] Settlement approval, payable reservation, payment recording and bank reconciliation are traceable.
- [ ] Configure the same integration secret in Parts production and ERP without exposing it in logs; verify event delivery through a non-sensitive handshake.

Acceptance: payment → fulfillment → partial/full refund → settlement reconciles to source IDs and balanced journals; replay is harmless; invalid signature is rejected. Production configuration is now verified: shared HMAC secret, tenant IDs and endpoint URLs match; actual signed event delivery and balanced-journal reconciliation remain unverified.

## Workstream B — Inventory and procurement
- [ ] ERP is the sole writer for physical stock; document and disable legacy competing mutations.
- [ ] Complete item/SKU/unit mapping, barcode support and unit conversions.
- [ ] Batch/serial/expiry tracking where required.
- [ ] Purchase request → approval → purchase order → receipt → supplier invoice/AP workflow.
- [ ] Transfers, counts, adjustment approvals, returns and stock valuation/cost layers.
- [ ] Automatic accounting events for receipt, issue, variance and valuation.
- [ ] Per-SKU/per-warehouse reconciliation against Parts projections.

Acceptance: purchase receipt changes on-hand and valuation correctly; issue/reservation/return produce traceable movements and journals; count variance requires approval; Parts projection matches ERP after sync.

## Workstream C — Finance
- [ ] Declare one authoritative finance ledger and retire/bridge duplicate legacy finance paths.
- [ ] Chart of accounts, fiscal periods, posting controls, close/reopen approval and immutable audit.
- [ ] AR/AP lifecycle, aging, allocations, partial payments and credit notes.
- [ ] Bank statement import, matching rules, unmatched queue and reconciliation sign-off.
- [ ] Tax configuration and export packages appropriate to the operating jurisdiction.
- [ ] Automated posting from inventory, payroll, commerce, refunds and settlements.
- [ ] Period close trial balance, income statement, balance sheet and audit evidence.

Acceptance: every operational source transaction has a unique journal reference; journals balance; closed periods reject ordinary posting; reversal is append-only and approved.

## Workstream D — HR and payroll
- [ ] Employee lifecycle, org structure, job/grade, contracts and effective-dated changes.
- [ ] Attendance import, shifts, holidays, overtime and approved corrections.
- [ ] Leave accrual, approval, carryover and payroll impact.
- [ ] Payroll rules configurable by legal entity and effective date (tax, insurance, deductions and allowances).
- [ ] Payroll preview → exception review → approval → locked run → payslip.
- [ ] Payslip PDF, bank export/payment evidence and accounting journal.
- [ ] Employee self-service permissions and privacy boundaries.

Acceptance: test cases cover hire, termination, unpaid leave, overtime, commission, retroactive salary change and rounding; approved totals match independent fixtures. No production payroll until jurisdiction rules are signed off.

## Workstream E — Shared calendar and date/time
- [x] Replace date and payroll-month fields with one reusable, locally bundled React date-picker component; no runtime calendar CDN is required.
- [x] Support Jalali and Gregorian date selection; date fields persist canonical Gregorian ISO values.
- [x] Support true Jalali/Gregorian month selection for payroll; backend stores calendar system and exact Gregorian period boundaries.
- [ ] Add date-range and date-time selection to the shared component.
- [x] Persist user calendar preference across sessions in browser-local preference storage.
- [ ] Complete edge fixtures for leap years, Esfand 29/30, Nowruz/year boundary, month length, timezone and DST.
- [ ] Verify keyboard, screen-reader, mobile and offline accessibility.

Acceptance: round-trip conversion fixtures pass for both calendars; month picker selects YYYY-MM without day ambiguity; API payloads remain canonical and timezone-safe.

## Workstream F — UI and operations
- [ ] Replace monolithic static-page growth with maintainable module boundaries and shared design system.
- [ ] Add Integration Center, notifications, approval inbox, audit viewer and operational dashboards.
- [ ] Every list has search/filter/pagination/empty/error/loading states and permission-aware actions.
- [ ] Every mutation has validation, idempotency, confirmation for irreversible actions and audit reference.
- [ ] Persian-first UX with clear Gregorian/Jalali formatting and accessible RTL layout.

## Workstream G — security, reliability and release
- [ ] Origin TLS SAN assertion for every ERP hostname; fail deployment on mismatch.
- [ ] Certbot renewal/deploy hook uses available runtime shell and proves reload; no hidden hook errors.
- [ ] Keep Nginx changes restricted to marked ERP vhosts; preserve backup/rollback.
- [ ] PostgreSQL production-like integration tests and migration rollback/forward checks.
- [ ] Tenant isolation, authorization, rate limiting, input validation and secret-redaction tests.
- [ ] Backups with tested restore; queue persistence and dead-letter replay runbook.
- [ ] Metrics, structured logs, trace/correlation IDs, alerting and on-call runbook.
- [ ] Canary rollout and rollback evidence.

## Delivery sequence
1. P0 safety: origin TLS correctness, deployment assertions, secret/config health checks, backup/restore proof.
2. P1 integration foundation: identity decision, tenant mapping, inbox/outbox, Integration Center and master-data sync.
3. P2 commerce/inventory round-trip: reservation, cancellation, fulfillment, returns and stock projections.
4. P3 finance correctness: payment/refund/settlement reconciliation and authoritative ledger.
5. P4 operational modules: procurement, inventory costing, HR/payroll and statutory configuration.
6. P5 product quality: reusable calendar, modular UI, permissions, reporting, observability and E2E suite.

## Evidence log
| Date | Change / test | Evidence | Result |
|---|---|---|---|
| 2026-12-29 | Baseline reviewed; integration contract and deployment workflow inspected | Integration implementation spec, Nginx deploy script, ERP deployment workflow and web shell | Baseline gaps recorded; no claim of production acceptance |
| 2026-12-30 | ERP release attempts through `0df47d3bd5a922b359cacdfd8d1ea4c5f9652398` | ERP Modular Foundation CI, Parts CI/CD and Finance Portal Smoke Test passed; root-inside-container inspection verified SANs for all three certificate lineages; Nginx reload retry then passed origin SNI for `erp.partstator.ir`, `identity.partstator.ir` and `api.erp.partstator.ir`; all three HTTPS smoke tests passed | Production TLS and isolated ERP deployment verified. No active tenant with exact slug `statour` was found; finance events and Parts snapshot staging remain blocked until a safe tenant mapping/bootstrap is completed. |

## Non-negotiable reporting rule
Each delivered item records code/commit, automated test, production-like test, deployment run and observed result. If one is absent, mark it partial or unverified. Never report a feature complete solely because its page or endpoint exists.


| 2026-12-30 | Tenant bootstrap, Parts configuration and ERP deployment after SQL bootstrap fix (`17d15836954aef234ba0d0003883f67ae9c8fe88`) | PR #407 CI passed including PostgreSQL 16 idempotent tenant/warehouse bootstrap; ERP Modular Foundation CI and Parts CI/CD passed; deployment run `52746004949` succeeded; active Statour tenant resolved, MAIN warehouse ready, read-only snapshot staging enabled; shared HMAC keys and finance/inventory tenant IDs match; Parts backend health passed; origin SAN/SNI and HTTPS smoke tests passed for all three ERP domains | Deployment and integration configuration verified. No stock created; inventory reservations and stock projection intentionally remain disabled. Live snapshot content, finance event posting, Parts user SSO and full order→reserve→fulfill→refund→ledger E2E remain unverified. |


| 2026-12-30 | Parts inventory saga and stale projection retry handling | PR #408 merged (`420610a06cd6f035565e9ddc501a976e0d464ecf`); Parts CI tests, Docker builds and production deploy `52747224551` succeeded. PR #409 merged (`43d812c35bb1a69806f02745596c9c9f6540a877`); ERP CI and inventory regression tests passed, including explicit stale-version 409 acknowledgement while preserving other conflict failures; ERP deploy `52748262579` succeeded with all services healthy and all three HTTPS origin smoke tests passed. | Code and deployment verified. Cancellation/fulfillment/reservation and stock projection flags remain disabled in production pending SKU mapping, opening-balance reconciliation and controlled order-line E2E acceptance. |
