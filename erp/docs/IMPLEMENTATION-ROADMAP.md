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
Account tree, fiscal periods, journal posting/reversal, receivables/payables, cash/bank, payment methods, settlements, partner contracts, commission rules, reconciliation and payment provider adapters.

## Milestone 3 — Inventory
- [x] Item master, warehouses, locations, stock movement ledger, reservations, release, transfers and physical counts with approval adjustments.
- [x] Supplier registry, purchase orders, explicit approval, partial receipts and idempotent stock posting.
- [ ] Purchase returns, serial/batch/expiry tracking, unit conversions, costing/valuation and finance integration.

## Milestone 4 — HR and payroll
Employee files, contracts, compensation rules, attendance, shifts, leave, payroll periods, payslips, advances, loans, deductions, tax/social insurance jurisdiction packs, sales commissions and payroll accounting export.

## Milestone 5 — Commerce and procurement adapters
Parts order/payment outbox integration, supplier purchasing, purchase receipts, fulfillment, invoices, returns and refund workflows.

## Milestone 6 — Workflow, notifications and reporting
Approval matrices, due-date engine, reminders, email/SMS/in-app channels, retry/dead-letter queues, operational dashboards and audit-linked reports.

## Release gate
No module is marked production-ready until automated tests, security review, migration/rollback plan, backup restore test, monitoring, documentation and live smoke tests pass.
