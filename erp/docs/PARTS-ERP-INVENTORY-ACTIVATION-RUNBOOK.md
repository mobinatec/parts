# Parts ↔ ERP Inventory Activation Runbook

## Safety gates

The inventory integration is implemented but intentionally disabled by default. Do not enable either feature flag until all checks below are completed. The integration secret must be set independently in the Parts production environment and the ERP inventory/API Gateway environment; never put the secret in source control, support messages or logs.

## 1. Establish the tenant and warehouse

1. Create or identify the production ERP tenant and record its UUID.
2. Configure `ERP_INVENTORY_TENANT_ID` consistently in Parts and ERP.
3. Create the warehouse(s) that will own the sellable Parts catalog and record the warehouse code.
4. Configure `ERP_INVENTORY_WAREHOUSE_CODE` in Parts for reservation requests.
5. Ensure the API Gateway tenant membership and inventory service tenant scope refer to the same tenant.

## 2. Reconcile SKU master data and opening balances

1. Configure the Parts product snapshot URL and shared HMAC secret, then enable `ERP_PARTS_PRODUCT_SYNC_ENABLED=true` for the configured tenant.
2. Review the Integration Center product sync status. The worker imports products by stable external ID and SKU, adopts an existing manual ERP item only when its SKU matches exactly, and never overwrites stock balances.
3. Enable `ERP_PARTS_PARTNER_SYNC_ENABLED=true` after reviewing customer, seller, order and payment fields. The finance service imports customers, marketplace stores and suppliers; marketplace commission percentages are mirrored into seller contracts; order/payment snapshots are stored for reconciliation. Snapshot import does not post ledger journals by itself. Payout bank details are deliberately not copied by this sync.
4. Resolve missing OEM/SKU records and any conflicting ERP SKU assignments. Products without a SKU are skipped and counted as warnings.
5. Import opening stock into ERP by warehouse, preserving the agreed unit of measure.
6. Compare per-SKU available quantity in Parts with ERP aggregate on-hand minus active reservations.
7. Record an approved reconciliation snapshot and sign-off before enabling projection or reservation.

The projection receiver rejects duplicate OEM matches and missing SKUs. Missing/ambiguous mappings remain visible in the ERP projection outbox and can be retried after correction.

## 3. Configure secure delivery

- Set the same `STATOUR_FINANCE_INTEGRATION_SECRET` value in Parts production and ERP. Use the existing deployment secret-management process; do not print or expose the value.
- Parts reservation URL: `https://api.erp.partstator.ir/internal/v1/inventory/parts/reservations`.
- ERP stock projection URL: `https://api.partstator.ir/api/v1/integrations/erp/stock-projection`.
- Confirm both services can reach the counterpart over HTTPS and clocks are synchronized.
- Confirm the ERP origin TLS SAN checks pass for all ERP hostnames before relying on live delivery.

## 4. Enable in stages

1. Confirm product sync status is `SYNCED` or `SYNCED_WITH_WARNINGS` and all warnings are understood.
2. Enable `ERP_STOCK_PROJECTION_ENABLED=true`. Verify receipt, reservation, release, fulfillment and count adjustments update Parts stock correctly. Monitor `/api/v1/inventory/stock-projections/status` and use `/api/v1/inventory/stock-projections/retry` only after fixing the reported cause.
3. Reconcile the full catalog and available quantities again after projection is flowing.
4. Enable `ERP_INVENTORY_RESERVATIONS_ENABLED=true` in Parts only after projection and opening balances are accepted.
5. Test one controlled direct-catalog order: order creation → ERP reservation → payment gate → payment → warehouse fulfillment → ERP issue → Parts stock projection.
6. Test unpaid cancellation before payment: release reservation and verify available stock returns.
7. Test duplicate event delivery and a temporary ERP outage; confirm retries are idempotent and payment remains blocked until reservation is confirmed.

Marketplace-offer orders are intentionally unsupported in ERP reservation mode until seller/warehouse mapping is implemented.

## 5. Monitoring and rollback

- Inspect ERP stock projection counts and latest failure in the ERP Integration Center.
- Inspect Parts inventory outbox state through the order lifecycle and tracking APIs; retry failed events only after correcting the cause.
- If a mismatch appears, stop new checkout reservations by setting `ERP_INVENTORY_RESERVATIONS_ENABLED=false`; do not delete pending outbox events or manually edit stock balances.
- Keep `ERP_STOCK_PROJECTION_ENABLED` enabled during reconciliation if projections are the agreed source of truth; disable only under a documented rollback decision.
- Preserve outbox rows, order tracking events and ERP stock movements for audit and replay.

## Acceptance evidence

Activation is accepted only when a controlled order, cancellation and fulfillment round-trip has matching order-line IDs, reservation IDs, movement IDs, available quantities and source versions in both systems, with no duplicate movement and no unexplained stock variance.
