# Parts ↔ Statour ERP Integration

## Purpose

Connect the Parts commerce application to the reusable ERP without coupling the ERP databases to the Parts database. The Parts application remains a commerce channel; ERP owns inventory and accounting ledgers.

## System-of-record decisions

| Data | Authoritative owner | ERP behavior | Parts behavior |
|---|---|---|---|
| Customer identity/profile | Parts | Store external customer ID and operational snapshot; do not duplicate credentials | Owns login, password, contact verification |
| Seller/store profile | Parts | Store external seller/store ID, contracts, payable subledger | Owns seller onboarding and marketplace storefront |
| Product catalogue and SKU mapping | Parts initially | Maintain ERP item mapping, units, warehouse and cost data | Owns storefront content, descriptions, images and offer presentation |
| Physical stock, reservations, movements | ERP | Sole writer; append-only movement ledger and reservation lifecycle | Read available-to-sell projection; no independent stock edits |
| Orders and order status | Parts | Consume order facts and fulfillment commands; keep external order ID | Owns customer checkout and order lifecycle |
| Payment provider result | Parts/provider | Consume verified payment/refund events and post accounting journals | Owns provider callback and proof of payment |
| Journals, receivables, payables, settlements | ERP | Sole writer | Receives status/projection only |

Product identity is mapped using a stable external product/part ID plus SKU. SKU changes must be explicit mapping events; never silently match by product name.

## Integration transport

Use versioned HTTPS APIs for synchronous commands and transactional outbox/inbox for asynchronous facts. Every event envelope contains:

- `event_id` (UUID), `event_type`, `schema_version`
- `tenant_id`, `producer`, `occurred_at`
- `correlation_id`, optional `causation_id`
- `data` with immutable external IDs and integer minor-unit money values

Authenticate service calls with HMAC-SHA256 over timestamp + exact raw request body, enforce a short timestamp window, compare signatures in constant time, and rotate secrets. Never expose integration credentials to browsers.

Each consumer stores event IDs in an inbox with a unique constraint. Retries are at-least-once; handlers must be idempotent. Failed messages go to a visible dead-letter/review queue with replay controls and audit history.

## Inventory lifecycle

1. ERP is the only writer of physical stock. Opening balances are imported once as an approved opening-stock count with source reference.
2. Parts sends order-created/paid facts with order ID, line ID, external product ID, quantity, and warehouse/fulfillment scope.
3. ERP maps each external product to an ERP item and atomically reserves stock using an idempotency key derived from the Parts order/line and reservation version.
4. Parts receives reservation result and available-to-sell projection. Checkout must not promise quantity that ERP has not reserved.
5. Cancellation releases an active reservation. A dispatched/fulfilled order converts the reservation into an issue movement. Returns create a separate inspection/return receipt; they do not automatically become sellable until accepted.
6. Every stock mutation publishes a versioned stock projection event. Parts applies only newer versions and acknowledges the event.
7. Periodic reconciliation compares per-SKU, per-warehouse quantities and reports differences. It must not auto-adjust physical stock; an authorized count/adjustment in ERP resolves discrepancies.

Never run independent stock decrement logic in both systems. During connector outage, use an explicit policy: disable affected checkout or use only a bounded, previously issued availability snapshot with a short expiry; do not silently accept unreserved orders.

## Commerce and finance lifecycle

- Customers, sellers, products, offers, orders, payment transactions, refunds and shipment/tracking data are synchronized by external ID, with read-only projections in ERP where ERP is not the system of record.
- Verified payment events create customer-advance / gateway-clearing journals; payment success is not revenue recognition.
- Fulfillment events allocate seller payable and platform revenue according to the accepted contract snapshot.
- Refunds before fulfillment reverse advances/clearing. Refunds after fulfillment require seller payable and revenue reversal workflow and must enter review if allocation cannot be proven.
- Seller settlement is calculated from posted payable balances and contract versions. Approval reserves payable; payment recording requires a bank/cash account and external transfer reference. The ERP does not claim to execute a bank transfer unless a bank integration confirms it.
- Reconcile provider settlements and bank statement lines against journals; never infer payment success from browser redirects.

## Operator experience

Provide one Integration Center with:
- connection health and last successful sync per resource;
- counts for pending, processed, retried, failed and review-required events;
- searchable customer, seller, product, order, payment and stock mapping lists;
- per-event timeline showing source ID, destination ID, correlation ID and outcome;
- safe retry/replay for idempotent events;
- stock reconciliation by SKU and warehouse;
- plain-language actions: «همگام‌سازی»، «بررسی خطا»، «تلاش دوباره»، «مشاهده اختلاف موجودی»;
- approvals for stock adjustments, refunds after fulfillment and seller payouts.

Use guided workflows with progressive disclosure: show the next required action, explain its consequence in Persian, and hide accounting jargon unless the user opens details. Never hide approvals or irreversible actions.

## Rollout gates

1. Read-only catalog/customer/seller/order/payment import in a sandbox tenant.
2. External ID mapping and duplicate/replay tests.
3. Stock opening-balance reconciliation and read-only available-to-sell projection.
4. Reservation/cancel/fulfillment/return round-trip tests, including concurrent checkout and connector outage.
5. Finance payment/refund/fulfillment/settlement reconciliation tests.
6. Enable one warehouse and a limited product cohort, monitor differences, then expand.
7. Production enablement only after credentials, tenant mapping, warehouse mapping, event delivery and rollback procedure are verified.

## Current implementation boundary

The ERP currently has a signed Parts-to-Finance payment event ingress and finance inbox/journal posting, plus fulfillment/refund accounting handlers and ERP inventory primitives. Inventory exposes tenant-scoped reservation creation, release and fulfillment. Fulfillment converts one active reservation into one issue movement, decrements stock and marks the reservation fulfilled with idempotent replay protection. A server-to-server bridge verifies the Parts HMAC signature at the API gateway and forwards reservation lifecycle commands to inventory using the internal service token. Inventory resolves SKU and warehouse code, validates tenant scope, creates reservations with event-ID idempotency, and supports idempotent release and fulfillment transitions by the same reservation event ID. Parts now has a dedicated inventory outbox consumer. When `ERP_INVENTORY_RESERVATIONS_ENABLED=true` and the tenant, warehouse, endpoint and shared HMAC secret are configured, direct-catalog order lines are persisted as reservation commands in the same database transaction as the order. The worker retries delivery to the signed gateway bridge; the payment endpoint remains blocked until every line reservation is acknowledged, and exhausted retries move the order to `STOCK_REVIEW`. This mode deliberately rejects marketplace-offer orders for now and does not decrement the legacy Parts stock fields while ERP reservation mode is active. The feature flag remains disabled by default and must not be enabled until ERP opening balances, SKU mappings, tenant and warehouse are reconciled. Parts cancellation and warehouse fulfillment commands are now wired to ERP release/fulfillment transitions by the inventory outbox lifecycle worker. ERP also has a durable stock-projection outbox: after receipt, issue, transfer, reservation, release, fulfillment or count adjustment, it recomputes aggregate available stock for the configured tenant and queues a versioned projection. A signed worker sends these projections to the Parts receiver; stale versions are harmless, and the receiver rejects ambiguous duplicate SKU mappings instead of updating an arbitrary product. Stock projection remains disabled by default and requires the same HMAC secret, configured tenant, matching SKU, and Parts endpoint before activation. Tenant-scoped stock-projection status and retry APIs expose delivery counts/latest error and allow authorized tenant members to requeue exhausted projections after the mapping or endpoint issue is corrected. A paginated, HMAC-signed Parts product snapshot consumer now upserts ERP inventory items by stable external ID and SKU, with manual-item adoption safeguards and a cursor/status record; it is disabled by default. The Integration Center now exposes product-sync and stock-projection status/retry controls. Customer, marketplace-store and supplier snapshots now synchronize into a tenant-scoped ERP business-partner registry, and marketplace seller commission percentages are mirrored into ERP partner contracts. Order and payment snapshots are also imported into read-only finance reconciliation registers by stable external IDs. These snapshot records do not themselves post journals or replace the signed payment/fulfillment/refund event inbox; ledger posting still follows the event handlers. All snapshot workers are separately feature-flagged. A complete operational sales-order workflow, automated refund round-trip, full cross-resource mapping, and production reconciliation remain incomplete. The end-to-end workflow remains staged rather than live until tenant, SKU, warehouse and HMAC configuration are reconciled and a controlled production test is accepted. This document is the contract and rollout specification, not a claim that the full integration is live.
