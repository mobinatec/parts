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
- Snapshot exports use resource-specific allowlists: customer full names/contact/address/postal data, seller/supplier personal contact and payout identifiers, order recipient/contact/address fields, and payment customer/provider references are excluded before the payload reaches ERP. Customer display names are reduced to a business name or an opaque external-ID label. Any future field addition requires a privacy test update.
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

## Current operational configuration

The production deployment bootstraps the signed finance bridge from the protected `ERP_FINANCE_TENANT_ID` secret and enables read-only snapshot staging every 15 minutes (up to three pages per resource per sweep). The Core scheduler has a dedicated outbound-only network to reach the Parts HTTPS API; staged data remains non-operational until a platform administrator applies an approved mapping. It writes the tenant ID and documented snapshot URL into the ERP-only `.env`, and writes the Finance/Inventory gateway URLs plus matching tenant IDs into the Parts production `.env.production`. The Parts backend is recreated only when those settings change and must return healthy before the ERP vhosts are published. The inventory reservation flag remains disabled by default; this bootstrap does not enable physical stock reservation or stock projection.

The Core Integration Center uses these server-only environment values:

- `PARTS_SNAPSHOT_URL`: absolute HTTPS URL of the Parts `/api/v1/integrations/erp/snapshot` endpoint.
- `PARTS_STOCK_PROJECTION_URL`: absolute HTTPS URL of the Parts `/api/v1/integrations/erp/stock-projection` endpoint.
- `STATOUR_FINANCE_INTEGRATION_SECRET`: the same HMAC key used by the Parts production backend. The automated ERP deploy reads this from the existing Parts production environment file when the GitHub environment secret is blank, and refuses a mismatch when both are supplied.
- `PARTS_INTEGRATION_TENANT_ID`: exact UUID of the ERP tenant authorized for this Parts connection.
- `PARTS_STOCK_PROJECTION_ENABLED` and `PARTS_STOCK_PROJECTION_URL`: remain disabled/empty until SKU and warehouse mappings plus opening stock have been reconciled.

Never put these values in browser configuration or commit them. The Integration Center reports readiness booleans only. A platform administrator can run one page per resource; each run records a cursor and immutable source IDs in the staging registry. Staged records are not operational ERP master records until an authorized mapping and domain-specific application workflow are completed. Platform administrators can explicitly apply staged Parts customers and suppliers into the Finance business-partner registry; this action is tenant-checked, idempotent, audited and creates an active source-to-ERP mapping. Applying a partner does not create invoices, receivables, payables or journal entries; those require separate reviewed business transactions. The scheduler stages customers, sellers, suppliers, products, orders and payments; it does not create finance journals, inventory balances or customer master records from snapshots. Product records have an operator-triggered application action that creates or matches an Inventory item by tenant + SKU and records the external-ID mapping; only piece-based units are accepted, and this action never creates opening stock. Customer, seller, supplier, order and payment records remain staged pending their domain-specific application workflows.

## Current implementation boundary

The ERP currently has a signed Parts-to-Finance payment event ingress and finance inbox/journal posting, plus fulfillment/refund accounting handlers and ERP inventory primitives. Inventory exposes tenant-scoped reservation creation, release and fulfillment. Fulfillment converts one active reservation into one issue movement, decrements stock and marks the reservation fulfilled with idempotent replay protection. A server-to-server bridge verifies the Parts HMAC signature at the API gateway and forwards reservation lifecycle commands to inventory using the internal service token. Inventory resolves SKU and warehouse code, validates tenant scope, creates reservations with event-ID idempotency, and supports idempotent release and fulfillment transitions by the same reservation event ID. Parts now has a dedicated inventory outbox consumer. When `ERP_INVENTORY_RESERVATIONS_ENABLED=true` and the tenant, warehouse, endpoint and shared HMAC secret are configured, direct-catalog order lines are persisted as reservation commands in the same database transaction as the order. The worker retries delivery to the signed gateway bridge; the payment endpoint remains blocked until every line reservation is acknowledged, and exhausted retries move the order to `STOCK_REVIEW`. This mode deliberately rejects marketplace-offer orders for now and does not decrement the legacy Parts stock fields while ERP reservation mode is active. The feature flag remains disabled by default and must not be enabled until ERP opening balances, SKU mappings, tenant and warehouse are reconciled. Parts shipment now enqueues an idempotent fulfillment command so ERP converts the reservation into an issue movement at dispatch; cancellation before shipment enqueues a release command. The outbox dispatcher waits for the original reservation request to resolve before applying either transition, and cancellation after shipment is rejected in favor of a return workflow. This is still a feature-flagged staged reservation lifecycle, not a fully live end-to-end inventory authority: stock projections remain disabled until mapping/opening-balance acceptance, marketplace-offer orders remain unsupported in reservation mode, domain application of staged customer/seller/order/payment records remains incomplete, and Integration Center/return/reconciliation UI remains incomplete. The shared secret, tenant, warehouse and SKU mapping must be proven in production before enabling the flag. This document is the contract and rollout specification, not a claim that the full integration is live.


## Staged order invoicing (ERP draft workflow)

The Integration Center can now convert a staged Parts order into one ERP customer-invoice draft. The action is restricted to the configured Parts integration tenant, an active mapped customer, and an order in a confirmed/paid/processing/completed/fulfilled state. The Parts snapshot carries only the customer's source external ID as a pseudonymous join key; customer names, phone numbers, email addresses, postal codes and shipping addresses remain excluded from order records. This key is used only to resolve the already-imported ERP customer partner.

The conversion calls the Finance service over the private service-token channel. Finance independently verifies the tenant header, source customer mapping, currency-specific receivable/revenue accounts, and idempotency key. Replays return the same draft invoice; changed amount/currency for an existing source order are rejected. Amount conversion is fail-closed and requires explicit configuration of `PARTS_ORDER_CURRENCY`, `PARTS_ORDER_AMOUNT_MULTIPLIER`, `PARTS_AR_ACCOUNT_CODE` and `PARTS_REVENUE_ACCOUNT_CODE`; no currency or rial/toman multiplier is guessed. A created invoice remains `DRAFT`: this workflow does not post a journal, create a receipt, mark a payment as received, transfer inventory, or initiate/approve a seller settlement. Posting, payment matching and seller settlement remain separate reviewed actions.
