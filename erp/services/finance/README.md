# ERP Finance service

This is the tenant-isolated finance bounded context used only by the ERP gateway. It has its own source tree, runtime image and PostgreSQL database. The legacy `finance-service/` portal and its data model are deliberately unchanged.

All requests must arrive through the private ERP gateway and carry the gateway-injected `X-ERP-Service-Token`, `X-Tenant-ID`, `X-ERP-Subject` and `X-Tenant-Role` headers. The gateway verifies OIDC and active tenant membership before proxying. Direct host ports are not published.

Amounts are integer minor units, journals are balanced and append-only through the API, source-event uniqueness prevents duplicate postings, and tenant IDs scope every business table and query. Corrections must be represented by compensating/reversal entries; no journal update/delete endpoint is exposed.

The initial API covers tenant chart of accounts, balanced journals, partner contract models, idempotent settlement requests and idempotent integration-event intake. It does not yet execute bank payouts, process provider webhooks end-to-end, calculate tax, or replace a reviewed statutory accounting implementation. Alembic migrations, audit log, reversal workflow, reconciliation and payment outbox consumer remain required before production.
