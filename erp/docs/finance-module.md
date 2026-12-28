# Finance bounded context (ERP)

## Isolation and trust boundary

The ERP finance service lives in `erp/services/finance/`, has a separately built image and connects only to the dedicated `erp_finance` PostgreSQL database on the private `finance-data` network. It does not import or alter the legacy `finance-service/` portal or its tables.

The browser never supplies trusted tenant identity. The API Gateway validates the Keycloak access token, asks Core to verify active membership for the requested `X-Tenant-ID`, applies the finance role policy, then injects `X-ERP-Service-Token`, `X-ERP-Subject`, `X-Tenant-ID` and `X-Tenant-Role` over the private service network. The Finance API rejects requests without the shared internal token and a valid tenant/user context. No Finance API host port is published.

Every business table has a tenant key. Every read/write query scopes records to the verified tenant. Account codes, journal references, source-event IDs, settlement idempotency keys and integration event IDs are unique within a tenant, not globally.

## Current API

All paths are relative to the gateway prefix `/api/v1/finance`:

| Method | Path | Purpose |
|---|---|---|
| GET/POST | `/accounts` | Tenant chart of accounts |
| GET/POST | `/journal-entries` | Read and post balanced journals |
| GET/POST | `/contracts` | Partner settlement/commission models |
| GET/POST | `/settlements` | Idempotent settlement requests |
| POST | `/events` | Idempotent tenant-scoped event intake for authenticated ERP finance users |

Money is represented as integer minor units, never binary floating point. A journal requires at least two lines, exactly one positive debit or credit per line, equal debit and credit totals, active accounts belonging to the same tenant, and matching currencies. Source + source ID uniqueness prevents duplicate financial postings. Posted journals have no update/delete API; corrections must use compensating entries.

Supported contract model identifiers include marketplace, reseller, hybrid, partnership, commission, fixed fee and revenue share. The current model stores the contract configuration; settlement calculation and execution are not yet implemented.

## Signed commerce integration

Parts payment confirmations use a separate HMAC-authenticated ingress at `/internal/v1/integrations/parts/events`, exposed through the gateway as `/internal/v1/finance/parts/events`. It validates the exact raw-body signature, a five-minute timestamp window and a tenant UUID from the signed envelope, then stores the event under a tenant-scoped unique event ID. The receiver never trusts a tenant ID from an unsigned browser header.

The Parts callback writes its outbox row in the same transaction as the verified Zarinpal payment update. A background dispatcher sends signed events with retry/backoff and deduplication. See [payment-integration.md](payment-integration.md) for the deployment contract.

The receiver currently records the event as `RECEIVED`; automatic journal generation from those events is a subsequent stage, not yet enabled.

## Tests

`tests/test_tenancy.py` verifies:
- direct requests without the gateway token are rejected;
- two tenants can use the same account code without colliding;
- each tenant only sees its own chart and settlements;
- a journal cannot reference another tenant's account;
- unprivileged tenant roles cannot write finance records;
- duplicate source events and settlement idempotency keys are rejected/replayed safely.

## Remaining production work

This is the first tenant-isolated finance foundation, not a finished accounting product. Before production, add reviewed Alembic migrations and database-level immutable-ledger protections; audit trails; fiscal periods and period locks; journal reversals; receivables/payables; bank accounts and reconciliation; contract versioning and settlement calculation; provider HMAC verification and transactional outbox/inbox worker with retries/dead-letter handling; automatic balanced postings for payment, refund, commission, payroll and inventory events; tax/statutory accounting configuration; reporting and backup/restore drills. No live bank payout is enabled.
