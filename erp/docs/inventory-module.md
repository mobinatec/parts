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

## Parts catalog integration

The ERP inventory module now exposes tenant-scoped catalog mapping between a Parts `part_id` and an ERP item plus destination warehouse:

- `POST /api/v1/inventory/parts-product-mappings` creates or updates the mapping for a Parts product.
- `GET /api/v1/inventory/parts-product-mappings` lists active mappings for the selected tenant.
- The ERP inventory workspace exposes the same mapping workflow to operators.
- On `commerce.payment.confirmed`, the gateway forwards the signed event's order lines to Inventory using the private service token. Inventory reserves the mapped quantities with deterministic order-line idempotency keys.
- Missing mappings are returned as `needs_mapping` for operator action. Insufficient stock returns a conflict; the gateway preserves the financial event and continues creating the Core inventory task for manual resolution.
- `ERP_INTERNAL_SERVICE_TOKEN` and `ERP_FINANCE_TENANT_ID` are injected into the Inventory container by Compose. The mapping table is created by Alembic revision `0002_parts_product_mapping`.

The mapping is not inferred from product names or SKU. An operator must explicitly map every Parts product to the correct ERP item and warehouse before automatic reservation can occur.

## Current limitations

This is an initial operational inventory slice. It does not yet include returns, serial/lot/batch tracking, expiry dates, multi-unit conversions, barcode scanning, FIFO/weighted-average valuation, landed costs, inventory-to-ledger posting, or a full audit/event outbox. Versioned migrations exist for the Parts mapping addition; production restore testing and live reservation verification remain outstanding.


## Procurement and supplier receiving

The inventory service now includes tenant-scoped suppliers, purchase orders and purchase receipts:

- Create suppliers with a tenant-unique code and contact details.
- Create purchase orders with one or more distinct items, ordered quantity, currency and integer minor-unit unit cost.
- Orders start as drafts and require an explicit approval before receiving.
- Goods can be received in multiple partial receipts into an active warehouse. Each receipt updates stock balances, appends stock movements and records receipt lines in one database transaction.
- Receipt idempotency keys are bound to the exact order, warehouse and line quantities. Replays do not post stock twice; reusing a key with different content is rejected.
- Receipt quantity cannot exceed the remaining ordered quantity. Orders move through `draft`, `approved`, `partially_received` and `received`.

API endpoints: `POST/GET /api/v1/suppliers`, `POST/GET /api/v1/purchase-orders`, `POST /api/v1/purchase-orders/{id}/approve`, and `POST /api/v1/purchase-orders/{id}/receipts`.

**Not yet implemented:** supplier invoices and AP liability posting, purchase returns, landed-cost allocation, multi-currency revaluation, item valuation (FIFO/weighted average), lot/serial/expiry tracking, and barcode workflows. The current unit cost is stored on the order line for downstream costing; it is not yet a financial posting.
