# Inventory module — first domain milestone

## Scope delivered
- Tenant-scoped warehouse and item master records.
- Receipt and issue movements with a stock ledger and current balance projection.
- Insufficient-stock protection and request idempotency.
- Tenant-scoped stock and movement queries.
- Decimal quantities (six fractional places); no floating-point arithmetic.

## API
All endpoints require `X-Tenant-ID` as a UUID. Movement creation also requires an `Idempotency-Key` header (8–120 characters).

- `POST/GET /api/v1/warehouses`
- `POST/GET /api/v1/items`
- `POST /api/v1/movements` with `movement_type=receipt|issue`
- `GET /api/v1/stock`
- `GET /api/v1/movements`

## Important limitations
This is an isolated development milestone, not production-ready inventory. Tenant header is only a development scope selector and is NOT authentication or authorization. Do not expose this service publicly until JWT validation, Core membership checks and resource-level authorization are enforced. Schema creation currently uses SQLAlchemy metadata bootstrap; replace with versioned Alembic migrations before production. Reservations, transfers, locations/bins, serial/batch tracking, costing/valuation, cycle counts, returns, audit actor identity, outbox publishing and integration tests remain planned.
