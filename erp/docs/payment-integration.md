# Parts → ERP Finance payment integration

## Event flow

1. Zarinpal callback verifies the payment with the provider. A browser redirect or the callback's `Status=OK` is never treated as proof of payment.
2. In the same Parts database transaction that changes the payment transaction and order to `PAID/CONFIRMED`, the callback inserts one `finance_outbox_events` row with deterministic ID `parts-payment-{payment_transaction_id}`.
3. The Parts background dispatcher claims due rows with row locking, signs the exact JSON bytes using HMAC-SHA256 over `timestamp + "." + raw_body`, and sends the event to the ERP gateway.
4. The gateway forwards the signed request over the private finance network. Finance validates the HMAC, enforces a five-minute timestamp window, validates the tenant UUID and stores the event under a tenant-scoped unique key.
5. The Parts dispatcher marks successful deliveries as sent. Failures are retried with exponential backoff; after 12 attempts the row becomes `FAILED` for operator review. Stale processing locks are reclaimable after five minutes.

## Event content

The `commerce.payment.confirmed` envelope contains event ID/type/schema version, producer, occurrence time, correlation ID, ERP tenant ID, order/payment references, provider reference, IRR amount in Rials (integer minor units), customer reference, discounts/shipping and per-line gross, platform commission and seller net amounts.

## Required configuration

The same high-entropy `STATOUR_FINANCE_INTEGRATION_SECRET` must be configured in all three places:
- Parts production environment file `.env.production`;
- GitHub Actions `production` environment secret with that exact name (the isolated ERP deploy workflow forwards it to the ERP host);
- ERP runtime `erp/.env` (the deploy workflow writes/updates it from that secret).

Parts also requires:
- `ERP_FINANCE_INTEGRATION_URL=https://api.erp.partstator.ir/internal/v1/finance/parts/events`
- `ERP_FINANCE_TENANT_ID=<UUID of the company created in ERP>`

The tenant UUID is obtained after the first ERP tenant/company is created. If the URL, secret or tenant mapping is absent, the dispatcher leaves events pending; it does not discard them or send them to an arbitrary tenant.

## Current boundary / not yet complete

This stage guarantees transactional capture and signed, idempotent delivery into the Finance integration inbox. The Finance receiver currently records the event as `RECEIVED`; it does **not yet** automatically create the final accounting journal, allocate discounts/shipping, release seller payable balances, execute payouts or reconcile the bank. Those operations require the next event processor and reviewed account-mapping rules. No live ERP deployment or payment delivery has been performed from this branch.
