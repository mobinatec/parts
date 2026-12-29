# ERP Implementation Roadmap

## Milestone 0 — Modular foundation
- [x] Isolated project folder and compose project
- [x] Separate PostgreSQL databases, users, volumes and private networks
- [x] Independent Core, Inventory and HR service folders
- [x] Existing Finance service can run against its own isolated ERP database
- [x] Loopback-only local ports; no public proxy or DNS changes
- [ ] CI build and service/database integration tests
- [ ] Alembic migration baseline per service
- [ ] Runtime secrets management and production deployment design

## Milestone 1 — Core platform
Tenant/legal entity/branch registry, service-to-service auth, RBAC/permissions, audit log, API contracts, event envelope, outbox/inbox and module registry.

## Milestone 2 — Finance
- [x] Tenant-scoped chart of accounts, balanced integer-minor-unit journal posting and reversal.
- [x] Signed commerce payment/refund ingress, idempotent inbox, customer advances and fulfillment allocation.
- [x] Seller payable allocation, settlement approval and recording externally executed payments.
- [x] Bank statement import with exact manual journal-line reconciliation.
- [x] Trial balance and date-range income statement management reports.
- [x] Partner contract records.
- [x] Supplier invoice drafts/posting and partial accounts-payable payments with balanced journals and idempotency.
- [x] Customer invoice/receivables subledger, partial receipts, idempotency, due-date tracking and currency-separated aging buckets.\n- [ ] Contract-driven marketplace settlement calculation, fiscal periods/locks, tax packs, actual payment execution, payroll/inventory journal adapters and database-enforced immutable ledger.

## Milestone 3 — Inventory
- [x] Item master, warehouses, locations, stock movement ledger, reservations, release, transfers and physical counts with approval adjustments.
- [x] Supplier registry, purchase orders, explicit approval, partial receipts and idempotent stock posting.
- [ ] Purchase returns, serial/batch/expiry tracking, unit conversions, costing/valuation and finance integration.

## Milestone 4 — HR and payroll
- [x] Tenant-scoped employee/marketer files, employment contracts, attendance, leave approval and commission review.
- [x] Draft monthly payroll, payslips, draft adjustments and finalization with commission inclusion protection.
- [ ] Shifts/rostering, advances/loans, automated deductions, jurisdiction-specific tax/social insurance, payment execution and finance journal export.

## Milestone 5 — Commerce and procurement adapters
Parts order/payment outbox integration, supplier purchasing, purchase receipts, fulfillment, invoices, returns and refund workflows.

## Milestone 6 — Workflow, notifications and reporting
- [x] Finance trial balance and income statement reporting.
- [x] Tenant-scoped Core workflow task queue with assignee validation, due dates, priorities, controlled status transitions, audit events and source-event idempotency.
- [ ] Event-to-task rules for commerce, finance, procurement and HR events.
- [ ] Approval matrices, escalation/SLA engine, reminders, email/SMS/in-app channels, retry/dead-letter queues, operational dashboards and audit-linked reports.

## Release gate
No module is marked production-ready until automated tests, security review, migration/rollback plan, backup restore test, monitoring, documentation and live smoke tests pass.


## Receivables increment (2026-12-28)
- Customer invoices are tenant-scoped and use explicit receivable/revenue accounts; posting creates a balanced debit-AR/credit-revenue journal.
- Customer receipts support partial and final settlement with debit-bank/credit-AR journals, tenant-scoped idempotency, and strict outstanding-balance checks.
- Invoice list exposes due date, received/outstanding amounts and overdue days. Aging report groups open receivables into not-due, 1–30, 31–60, 61–90 and over-90 day bands, separated by currency.
- Persian Finance workspace now includes invoice creation, posting, receipt recording and aging display.


## Database migration foundation (2026-12-28)
- Added separate Alembic configuration, migration environment and initial schema baseline to each independent Core, Finance, Inventory and HR service.
- Each container now runs `alembic upgrade head` before starting its API. Production runtime disables the development `create_all` bootstrap; local/test runtime keeps it available.
- The first baseline is a bootstrap snapshot built from service metadata and is intentionally non-destructive on downgrade. Before a production data load, the baseline still needs a frozen/reviewed DDL snapshot and each future schema change must be an explicit reviewed revision with a backup/rollback plan.
- CI now runs each service migration against an isolated SQLite test database.
