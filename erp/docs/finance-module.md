# Finance bounded context (ERP)

## Isolation and trust boundary

The ERP finance service lives in `erp/services/finance/`, has a separately built image and connects only to the dedicated `erp_finance` PostgreSQL database on the private `finance-data` network. It does not import or alter the legacy `finance-service/` portal or its tables.

The browser never supplies trusted tenant identity. The API Gateway validates the Keycloak access token, asks Core to verify active membership for the requested `X-Tenant-ID`, applies the finance role policy, then injects `X-ERP-Service-Token`, `X-ERP-Subject`, `X-Tenant-ID` and `X-Tenant-Role` over the private service network. The Finance API rejects requests without the shared internal token and a valid tenant/user context. No Finance API host port is published.

Every business table has a tenant key. Every read/write query scopes records to the verified tenant. Account codes, journal references, source-event IDs, settlement idempotency keys and integration event IDs are unique within a tenant, not globally.

## Current API

All paths are relative to the gateway prefix `/api/v1/finance`:

| Method | Path | Purpose |
|---|---|---|
| GET/POST | `/accounts` | Tenant chart of accounts |
| GET/POST | `/journal-entries` | Read and post balanced journals |
| GET/POST | `/contracts` | Partner settlement/commission models |
| GET/POST | `/settlements` | Idempotent settlement requests and listing |
| POST | `/settlements/{id}/approve` | Approve a request only against available, unreserved seller payable |
| POST | `/settlements/{id}/paid?bank_account_code=...` | Record a verified external payout in the ledger; does not initiate a bank transfer |
| POST | `/bank-reconciliation/import` | Import idempotent bank statement lines against an active bank/cash asset account |
| GET | `/bank-reconciliation/lines` | List matched/unmatched statement lines, optionally by bank account |
| POST | `/bank-reconciliation/lines/{id}/match` | Manually match one statement line to an exact posted bank journal line |
| GET | `/events` | Tenant-scoped event processing queue and status filter (`RECEIVED`, `POSTED`, `NEEDS_REVIEW`) |
| POST | `/events` | Idempotent tenant-scoped event intake for authenticated ERP finance users |

Money is represented as integer minor units, never binary floating point. A journal requires at least two lines, exactly one positive debit or credit per line, equal debit and credit totals, active accounts belonging to the same tenant, and matching currencies. Source + source ID uniqueness prevents duplicate financial postings. Posted journals have no update/delete API; corrections must use compensating entries.

Supported contract model identifiers include marketplace, reseller, hybrid, partnership, commission, fixed fee and revenue share. The current model stores contract configuration. The initial seller-settlement workflow supports request, approval against an accrued/unreserved seller payable, and recording an externally executed payout against an explicit active bank/cash asset account. It does not calculate contract terms or initiate bank transfers.

## Signed commerce integration

Parts payment confirmations use a separate HMAC-authenticated ingress at `/internal/v1/integrations/parts/events`, exposed through the gateway as `/internal/v1/finance/parts/events`. It validates the exact raw-body signature, a five-minute timestamp window and a tenant UUID from the signed envelope, then stores the event under a tenant-scoped unique event ID. The receiver never trusts a tenant ID from an unsigned browser header.

The Parts callback writes its outbox row in the same transaction as the verified Zarinpal payment update. A background dispatcher sends signed events with retry/backoff and deduplication. See [payment-integration.md](payment-integration.md) for the deployment contract.

For `commerce.payment.confirmed`, Finance validates a positive integer `data.amount_minor` and posts one balanced journal in the same database transaction as the event inbox record:
- Debit account `1105` (gateway clearing; ASSET);
- Credit account `2205` (customer order advances; LIABILITY).

These system accounts are created per tenant on first use if absent. Existing accounts with those codes must have the expected type and currency and be active; otherwise the event is retained as `NEEDS_REVIEW` and no journal is posted. The journal source is `PARTS_PAYMENT` and its source ID is the immutable event ID, so a replay cannot create a second posting. Duplicate deliveries return the existing event status. Unknown event types and malformed payment amounts are retained in the tenant-scoped review queue, visible through `GET /api/v1/events?status=NEEDS_REVIEW`.

For `commerce.payment.refunded`, Finance accepts only an authenticated event that references a posted payment for the same order, includes an external gateway refund reference, matches the original currency and does not exceed the remaining refundable amount. Multiple partial refunds are accumulated against the original payment. For orders that have not yet been fulfilled, it debits customer advances (`2205`) and credits gateway clearing (`1105`) for the verified refund amount. The original payment row is locked while the cumulative refund limit is checked. Refund events are idempotent and retain invalid or excessive amounts in `NEEDS_REVIEW`. Refunds for fulfilled orders are deliberately held for manual review until seller-payable and revenue reversals are implemented; this event records a refund already executed externally and does not call the payment provider.\n\nWhen a paid order transitions to `DELIVERED` or `COMPLETED`, Parts writes a deterministic `commerce.order.fulfilled` event to its transactional outbox. Finance posts it only if the matching payment event and receipt journal are already posted, the amount and item totals reconcile, shipping allocation is zero, and each marketplace line satisfies `gross = seller net + platform commission`. The journal debits customer advances, credits seller-specific payable accounts (`21S{store_id}`) and recognizes direct-sale revenue / marketplace commission in `4100`. Unsupported discounts on marketplace orders, shipping charges, missing payment journals and inconsistent allocations remain `NEEDS_REVIEW`. Replays do not post twice.

Settlement approval checks that the seller payable has enough unreserved credit balance. Marking a settlement paid requires an explicit active bank/cash asset account and posts debit seller payable / credit bank. This records a payment already executed externally; it does not initiate a bank transfer. Refunds, contract-driven settlement calculation, Bank reconciliation supports explicit statement import and manual exact matching. It never guesses matches: bank ledger account, currency and signed amount must match, only a currently POSTED journal line is eligible, and a ledger line can be matched once. Duplicate external statement IDs are idempotent within a bank account. Contract-driven settlement calculation and statutory accounting remain separate workflows.

## Tests

`tests/test_tenancy.py` verifies:
- direct requests without the gateway token are rejected;
- two tenants can use the same account code without colliding;
- each tenant only sees its own chart and settlements;
- a journal cannot reference another tenant's account;
- unprivileged tenant roles cannot write finance records;
- duplicate source events and settlement idempotency keys are rejected/replayed safely;
- fulfillment requires a posted payment, reconciles item allocations and posts one balanced journal;
- marketplace fulfillment creates a seller payable and settlement approval/payment consumes it exactly once;
- missing payment references remain in the review queue;\n- partial and full refunds cannot exceed the confirmed payment and delivered-order refunds are held for review.

## Remaining production work

This is the first tenant-isolated finance foundation, not a finished accounting product. Before production, add reviewed Alembic migrations and database-level immutable-ledger protections; audit trails; fiscal periods and period locks; receivables/payables; bank statement import and exact reconciliation; contract versioning and settlement calculation; operational dead-letter controls and monitoring; automatic balanced postings for refund, fulfillment/revenue allocation, seller payable, commission, payroll and inventory events; tax/statutory accounting configuration; reporting and backup/restore drills. The current payment HMAC ingress, transactional outbox/inbox, retry worker, event deduplication and receipt journal are implemented and covered by CI. No live bank payout is enabled.


## Management reports

- `GET /api/v1/reports/trial-balance` returns posted debit/credit totals by tenant account, normal-side balances, and currency-separated control totals. It exposes whether each currency's trial balance is balanced; currencies are never netted against one another.
- `GET /api/v1/reports/income-statement?start_date=YYYY-MM-DD&end_date=YYYY-MM-DD` reports posted revenue and expense activity for an inclusive date range and calculates net income separately per currency.
- Both endpoints are tenant-scoped and use only currently posted journal entries. Reversed entries are excluded; their posted reversal entries remain in the report.

These are management reports, not a country-specific statutory financial statement pack. Closing entries, retained earnings roll-forward, fiscal periods/locks, tax statements and formal audited financial statements remain future work.


## Supplier invoices and accounts payable

- Create a tenant-scoped supplier bill as a draft with supplier identifier, invoice number, invoice/due dates, purchase-order reference, currency, total amount in integer minor units, expense/inventory account and accounts-payable liability account.
- Invoice number is unique per supplier and tenant; create requests are idempotent.
- Explicit posting creates a balanced journal: debit the selected expense or inventory asset account, credit accounts payable.
- Payments can be partial. Each payment creates a balanced journal: debit accounts payable, credit a matching-currency bank/cash asset account. The bill moves through DRAFT, POSTED, PARTIALLY_PAID and PAID.
- Payment idempotency keys are tenant-scoped and bound to the original bill. Overpayment, foreign-tenant records, inactive accounts and currency/type mismatches are rejected.
- APIs: POST/GET /api/v1/vendor-bills, POST /api/v1/vendor-bills/{id}/post, POST /api/v1/vendor-bills/{id}/payments.

This module records the supplier invoice and accounting settlement; it does not initiate a bank transfer. Matching invoices to specific purchase order/receipt quantities, tax/VAT line handling, credit notes/returns, payment approvals, aging reports and automatic invoice import remain future work.


## Customer invoices and accounts receivable

- Create tenant-scoped customer invoices with invoice/due dates, contract/source reference, currency, receivables asset account and revenue account.
- Explicit posting records a balanced journal: debit accounts receivable and credit revenue.
- Receipts may be partial or final. Each receipt records debit bank/cash and credit accounts receivable; receipt idempotency keys are tenant-scoped and bound to one invoice.
- Over-receipts, cross-tenant access, inactive accounts, wrong account types and currency mismatches are rejected.
- Invoice listing includes received/outstanding amounts, due date and overdue days. GET /api/v1/customer-invoices/aging groups open balances into not-due, 1–30, 31–60, 61–90 and over-90 day buckets, separately by currency.
- APIs: POST/GET /api/v1/customer-invoices, POST /api/v1/customer-invoices/{id}/post, POST /api/v1/customer-invoices/{id}/receipts, GET /api/v1/customer-invoices/aging.

This is the first receivables subledger. Credit notes, customer deposits, installment schedules, automated reminders, dispute/collection workflows, write-offs, contract-rated billing and automated bank-feed matching remain future work.
