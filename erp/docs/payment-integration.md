# Parts → ERP Finance payment integration

## Event flow

1. Zarinpal callback verifies the payment with the provider. A browser redirect or the callback's `Status=OK` is never treated as proof of payment.
2. In the same Parts database transaction that changes the payment transaction and order to `PAID/CONFIRMED`, the callback inserts one `finance_outbox_events` row with deterministic ID `parts-payment-{payment_transaction_id}`.
3. The Parts background dispatcher claims due rows with row locking, signs the exact JSON bytes using HMAC-SHA256 over `timestamp + "." + raw_body`, and sends the event to the ERP gateway.
4. The gateway forwards the unchanged signed body over the private finance network. Finance validates the HMAC, enforces a five-minute timestamp window, validates the tenant UUID and stores the event under a tenant-scoped unique key.
5. For `commerce.payment.confirmed`, the gateway also forwards order lines to Inventory. Inventory maps each Parts `part_id` to a tenant-scoped ERP item and warehouse, then reserves stock using a deterministic order-line idempotency key. Missing mappings are returned for operator action and insufficient stock is surfaced as an inventory exception; neither is allowed to erase the accepted financial event. 6. The gateway maps the versioned `data` envelope into a Core workflow event and creates an idempotent, tenant-scoped operational task. A Core timeout or failure returns a retryable gateway error; Finance's inbox, Inventory reservation keys and Core's task source reference make redelivery safe.
6. The Parts dispatcher marks successful end-to-end deliveries as sent. Failures are retried with exponential backoff; after 12 attempts the row becomes `FAILED` for operator review. Stale processing locks are reclaimable after five minutes.

## Event content

The `commerce.payment.confirmed` envelope contains event ID/type/schema version, producer, occurrence time, correlation ID, ERP tenant ID, order/payment references, provider reference, IRR amount in Rials (integer minor units), customer reference, discounts/shipping and per-line gross, platform commission and seller net amounts.

## Required configuration

The same high-entropy `STATOUR_FINANCE_INTEGRATION_SECRET` must be configured as a GitHub Actions production/repository secret and synchronized by both deployment workflows into:
- Parts production environment file `.env.production`;
- ERP runtime `erp/.env`.

The `ERP_FINANCE_TENANT_ID` secret must contain the UUID of the Parts operating company created in ERP. Both deployment workflows require this value and write it into the Parts runtime configuration. Both values must be identical across the two systems; do not generate independent secrets on each host.

Parts runtime configuration:
- `ERP_FINANCE_INTEGRATION_URL=https://api.erp.partstator.ir/internal/v1/finance/parts/events`
- `ERP_FINANCE_TENANT_ID=<UUID of the company created in ERP>`
- `STATOUR_FINANCE_INTEGRATION_SECRET=<shared high-entropy secret>`

The tenant UUID is obtained after the first ERP tenant/company is created. If the URL, secret or tenant mapping is absent, the dispatcher leaves events pending; it does not discard them or send them to an arbitrary tenant.

## Fulfillment and seller settlement

When an administrator changes a paid order to `DELIVERED` or `COMPLETED`, Parts inserts `parts-fulfillment-order-{order_id}` into the same database transaction as the status change. The event references `parts-payment-{payment_transaction_id}` and carries integer-Rial totals and the stored item-level marketplace commission / seller-net split. The outbox dispatcher sends it after earlier payment events in FIFO order.

Finance recognizes fulfillment only after the referenced receipt journal is posted and all item/order totals reconcile. It debits customer advances, credits marketplace seller payable per store and recognizes platform commission or direct-sale revenue. Shipping charges and marketplace discounts without an approved allocation policy are routed to `NEEDS_REVIEW`, not guessed. Settlement requests can then be approved against available seller payable and marked paid by selecting a bank/cash ledger account; marking paid only records a transfer already made outside ERP.

## Refund event contract\n\nAfter a refund has actually been confirmed by the payment provider or an authorized external process, the commerce backend may deliver a signed `commerce.payment.refunded` event with a unique `event_id`, tenant ID and `data` fields: `order_id`, `payment_event_id` (the original `parts-payment-{payment_transaction_id}`), positive integer `amount_minor`, `currency` and `refund_reference` (the external provider reference). Finance accumulates partial refunds against the original posted payment and rejects amounts above the remaining refundable balance. Only orders without a posted fulfillment event are automatically journaled (debit customer advances, credit gateway clearing). Refunds after fulfillment go to `NEEDS_REVIEW` pending seller and revenue reversal rules. This integration records a refund that has already occurred; it does not initiate a refund with Zarinpal.\n\n## Current boundary / not yet complete

This stage guarantees transactional capture, signed delivery into the Finance integration inbox, and idempotent fan-out of supported commerce lifecycle events into the Core operational task queue. For a valid `commerce.payment.confirmed` event, Finance posts a balanced journal in the same transaction as the inbox row: debit gateway clearing (1105), credit customer advances (2205). Replays return the original status and do not post twice. Malformed amounts and unsupported event types are retained as `NEEDS_REVIEW` and are visible to finance operators. This is intentionally not the final revenue allocation: refund workflows, contract-based settlement calculation, bank reconciliation, statutory tax/accounting and actual bank-transfer execution remain subsequent workflows. No live ERP deployment or payment delivery has been performed from this branch.


## Inventory product mapping

Before paid Parts orders can reserve stock automatically, each catalog `part_id` must be explicitly mapped in the ERP Inventory workspace to an ERP item and a destination warehouse. The mapping is tenant-scoped and can also be managed through `POST/GET /api/v1/inventory/parts-product-mappings`. Inventory's internal payment-confirmed endpoint is protected by `ERP_INTERNAL_SERVICE_TOKEN`; Compose injects this token and `ERP_FINANCE_TENANT_ID` into the inventory service. A missing product mapping is reported as `needs_mapping` and should be resolved by an inventory operator. No product mapping is guessed from names or prices.
