# Inventory module — API contract (v1)

All routes are tenant-scoped through the API Gateway. The gateway checks OIDC membership and requires an `owner`, `admin`, or `inventory` role for writes. Quantities use decimal precision of six places; item units are explicit text codes.

## Master data

- `POST /api/v1/inventory/warehouses`, `GET /api/v1/inventory/warehouses`
- `POST /api/v1/inventory/warehouses/locations` with `warehouse_id`, `code`, `name`
- `GET /api/v1/inventory/warehouses/locations?warehouse_id={uuid}`
- `POST /api/v1/inventory/items`, `GET /api/v1/inventory/items`

## Stock operations

- `POST /api/v1/inventory/movements` — receipt or issue. Requires an `Idempotency-Key`; issue operations cannot consume reserved quantities.
- `POST /api/v1/inventory/transfers` — atomic warehouse-to-warehouse transfer. Requires an `Idempotency-Key`; source and destination must be different warehouses.
- `GET /api/v1/inventory/movements` — movement history.
- `GET /api/v1/inventory/stock` — on-hand balances.
- `POST /api/v1/inventory/reservations` — reserve available stock with an idempotency key.
- `GET /api/v1/inventory/reservations?status=reserved` — list reservations.
- `POST /api/v1/inventory/reservations/{id}/release` — release an active reservation.
- `POST /api/v1/inventory/counts` — submit a physical count for review.
- `POST /api/v1/inventory/counts/{id}/approve` — approve count variance; creates an adjustment movement and updates on-hand stock in the same transaction.

Transfers lock balances in a stable warehouse-ID order and apply both sides in one database transaction. Active reservations are deducted from available quantity when issuing, transferring or reserving. Physical-count approval is rejected if the counted quantity would fall below active reservations.

## Current limitations

This is an initial operational inventory slice. It does not yet include procurement and purchase orders, supplier receipts/invoices, returns, serial/lot/batch tracking, expiry dates, multi-unit conversions, barcode scanning, FIFO/weighted-average valuation, landed costs, accounting integration, or a full audit/event outbox. The current schema is bootstrapped with SQLAlchemy metadata creation; versioned migrations and restore testing remain required before production.
