# ERP Master Architecture

## 1. Architecture decision

Use a modular platform with independently deployable bounded-context services and physically separate databases. Begin with a small number of services (Core, Finance, Inventory, HR) and extract additional contexts only when ownership and operational value justify it.

This is deliberately not a shared-schema monolith and not a premature fleet of dozens of microservices.

## 2. Bounded contexts and ownership

- **Core/platform:** tenant, legal entity, branch, identity references, role/permission definitions, module registry, workflow definitions, notification preferences and integration registry.
- **Finance:** chart of accounts, fiscal periods, journals, receivables, payables, cash/bank, settlements, contracts, commissions, tax configuration and reconciliation.
- **Inventory:** item references, units, warehouses, bins/locations, stock ledger, reservations, receipts, issues, transfers, counts, valuation and returns.
- **HR/payroll:** employee records, employment agreements, attendance, leave, compensation components, payroll periods, payslips, commissions payable and statutory rules by jurisdiction.
- **Sales/commerce adapter:** orders, customers, fulfillment and payment-provider callbacks. Parts is one adapter, not an ERP dependency.
- **Procurement:** supplier purchasing, purchase orders, goods receipts and supplier invoices.
- **Workflow/notifications:** due dates, assignments, approvals, reminders, delivery channels and retry state. May initially live in Core, then split if needed.

Each context is the sole writer of its own data. Other contexts store external IDs and read through APIs/events, never cross-database joins.

## 3. Database isolation

One PostgreSQL database and credentials per bounded context:
- erp_core
- erp_finance
- erp_inventory
- erp_hr

Use separate named volumes, private Docker networks and least-privilege users. Each service owns its Alembic migration history. Shared database servers may be used later for cost efficiency, but databases, users, backups, migrations and access boundaries remain separate.

## 4. Integration contract

- HTTP APIs for commands and immediate queries.
- Versioned event envelope for asynchronous facts.
- Transactional Outbox in the publishing service.
- Consumer Inbox / idempotency key in each consumer.
- At-least-once delivery with bounded retries and dead-letter handling.
- Correlation ID, causation ID, tenant ID, event ID, schema version and UTC occurrence time.
- Signed service-to-service requests; rotate credentials and never expose secrets in logs.

Example event envelope:

```json
{
  "event_id": "uuid",
  "event_type": "inventory.stock.received",
  "schema_version": 1,
  "tenant_id": "uuid",
  "occurred_at": "2026-01-01T10:00:00Z",
  "producer": "inventory",
  "correlation_id": "uuid",
  "causation_id": "uuid",
  "data": {}
}
```

Events describe facts, not instructions. Consumers validate schemas and authorization independently.

## 5. Financial and inventory invariants

- Posted journal entries are immutable; corrections use reversals.
- Every posted journal balances per currency.
- Money uses integer minor units or fixed-precision Decimal, never binary floating point.
- Payment success, revenue recognition and fulfillment are distinct facts.
- Inventory is derived from an append-only stock movement ledger; on-hand is a projection.
- Reservations do not silently decrement physical stock.
- Returns, cancellations and corrections create compensating records.
- Commission rules are versioned and retain the rule snapshot used for each calculation.

## 6. Security and tenancy

- Tenant and legal-entity scope is explicit on all business records.
- Authorization is enforced server-side at resource and action level.
- Separate service identities and database credentials.
- Sensitive HR/payroll fields have narrower permissions and audit trails.
- Secrets are supplied at runtime through secret management, not committed files.
- Audit events record actor, action, entity, before/after references, timestamp and correlation ID; secrets and unnecessary personal data are excluded.

## 7. Deployment portability

The ERP compose project, networks, volumes, environment and source live under `erp/`. No ERP container joins the Parts application database network. The local compose stack binds HTTP ports to loopback. Public routing and TLS are a separate deployment concern and must not modify unrelated virtual hosts.

## 8. Implementation sequence

1. Core tenant/entity registry, service contracts, identity and audit.
2. Finance ledger and treasury, then payment and settlement adapters.
3. Inventory stock ledger, reservation and warehouse operations.
4. HR employee/contract/attendance/payroll and commission integration.
5. Procurement and sales adapters.
6. Outbox/inbox event delivery, workflow, notifications and approval engine.
7. Unified frontends, reporting, observability, backup/restore and security tests.

## 9. Definition of done

A module is not production-ready merely because its container is healthy. It requires migrations, authorization, audit, domain validation, unit/integration/contract tests, failure/retry tests, backup/restore evidence, operational dashboards, user documentation and verified deployment.


## Core audit events

Core records platform-admin changes to tenant and membership state in its own database. Events carry the verified OIDC subject, action, resource identity, tenant scope, small structured details and creation time. The platform-admin-only `GET /api/v1/platform/audit-events` endpoint provides a bounded read view; the application exposes no update/delete operation for audit records. This is an application-level append-only control, not yet a database-enforced immutable audit ledger or a complete audit trail for every module write.
