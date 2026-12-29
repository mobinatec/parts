# Parts ↔ Statour ERP integration adapter

This adapter is the first deployable integration boundary for the Parts API. It uses the existing `STATOUR_FINANCE_INTEGRATION_SECRET`; the secret is server-side only and must be identical on both systems.

## Signed request format

Send JSON over HTTPS with:

- `X-Statour-Timestamp`: Unix seconds.
- `X-Statour-Signature`: lowercase hex HMAC-SHA256 of `timestamp + "." + exact_raw_request_body`.
- Secret: existing `STATOUR_FINANCE_INTEGRATION_SECRET`.

Timestamps outside a five-minute window are rejected. Bodies over 1 MB are rejected. Never send this secret from a browser or mobile client.

## Read-only Parts snapshots

`POST /api/v1/integrations/erp/snapshot`

Request body:

```json
{"resource":"products","after_id":0,"limit":100,"require_sku":true}
```

Supported resources: `customers`, `sellers`, `products`, `orders`, `payments`. Results are ordered by the stable Parts numeric ID and use `next_after_id` for cursor pagination. The response preserves the source identifier as `external_id`; ERP must store it as an external reference, not replace its own primary key.

The seller export returns marketplace stores in `items` and supplier master records in `supplier_entities`, each with its own cursor. Store owners are linked through `owner_user_external_id`. Product SKU is the Parts OEM value. ERP inventory imports request `require_sku=true`, so products without a usable OEM/SKU are excluded from inventory pages rather than blocking pagination. The product export labels the site's existing stock as `legacy_site_quantity`; ERP must not treat it as authoritative. ERP item SKU mapping must be explicit and must not silently match on product name.

## ERP → Parts stock projection

`POST /api/v1/integrations/erp/stock-projection`

Request body:

```json
{
  "event_id":"erp-stock-<unique-id>",
  "sku":"PARTS-OEM-001",
  "available_quantity":12,
  "source_version":1042
}
```

The projection updates the Parts product stock field only after HMAC verification. SKU must already map to a Parts product. Event IDs are idempotent: a replay with the same body returns the prior result; reuse with a different body returns HTTP 409. Each SKU also stores its last accepted monotonically increasing `source_version`; older or equal versions are rejected to prevent delayed messages from overwriting newer stock.

`available_quantity` must be the ERP's sellable quantity (on-hand minus active reservations and any safety stock), not raw physical on-hand. The ERP sender must aggregate only the warehouses configured for the Parts sales channel.

## Current implementation boundary

Implemented in this change:
- Signed, paginated snapshot export for customer, seller, product, order, and payment records.
- Manual, platform-admin initiated, paginated SKU-bearing product import from Parts into ERP inventory, with HMAC verification, tenant-scoped external-ID mapping, idempotent SKU upsert, conflict detection, and persisted sync runs/checkpoints.
- Product imports deliberately ignore `legacy_site_quantity`; ERP stock remains separate and authoritative only after warehouse mappings and sellable-quantity projection are configured.
- Signed stock projection receiver in Parts.
- Event idempotency and per-SKU source-version protection.
- Reuse of the existing integration secret; no new credential is introduced.

Still required before declaring live two-way sync:
- Extend the manual product importer to customers, sellers/stores, suppliers, orders, and payments; add scheduled/background execution and per-record reconciliation.
- ERP-side transactional outbox for stock projection delivery with retry/dead-letter handling.
- Reservation, cancellation, fulfillment, return, and reconciliation event round-trips.
- Live signed snapshot smoke tests against the production Parts API and a production ERP tenant.
- Integration Center review workflows for partial failures, SKU collisions and unit mismatches.
- Production deployment of the Parts API and ERP services after CI passes and the ERP PR is approved/merged.

Until those steps are complete, Parts and ERP are not yet continuously synchronized. The adapter is a secured integration boundary, not a claim that live sync is active.
