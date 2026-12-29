# ERP Delivery and Acceptance Matrix

This document is the delivery source of truth for the Statour ERP. A green build, a running container, or a reachable health endpoint is not evidence that a business workflow is complete. A capability is **accepted** only when its acceptance checks pass in an automated test and, where applicable, a production-like end-to-end test.

Status values: `GAP` = not implemented or not proven; `PARTIAL` = useful foundation exists but the full workflow is incomplete; `BLOCKED` = implementation depends on an external production setting or decision; `ACCEPTED` = acceptance evidence is linked below.

## Delivery gates

| Priority | Domain | Current status | Acceptance criteria |
|---|---|---|---|
| P0 | Origin TLS and deployment safety | PARTIAL | Each ERP SNI hostname serves a certificate whose SAN contains that exact hostname; deployment fails on mismatch; unrelated Nginx vhosts remain byte-for-byte unchanged; rollback is tested. |
| P0 | Parts ↔ ERP finance events | BLOCKED | Matching HMAC secret and tenant configuration on both production systems; confirmed payment, fulfillment and refund events are delivered, verified, idempotently posted, retried and reconciled. |
| P0 | Parts ↔ ERP master data | GAP | Customers, sellers/stores, products and SKU mappings import incrementally with stable external IDs, pagination checkpoints, update handling, dead-letter visibility and reconciliation. |
| P0 | Inventory ownership and projection | PARTIAL | ERP is the authoritative stock ledger; reservations, release, fulfillment, returns and adjustments produce versioned projections to Parts; stale/duplicate events are safe; quantities reconcile. |
| P1 | Identity and tenant lifecycle | PARTIAL | Existing Statour identities can enter ERP through an approved SSO/provisioning flow; tenant membership and role changes are synchronized; refresh/logout and authorization tests pass. |
| P1 | Finance | PARTIAL | Payment/refund/order postings, receivables/payables, seller settlements, bank reconciliation, period close and reversal controls are tested end to end with balanced journals. |
| P1 | Inventory and procurement | PARTIAL | SKU/UOM mapping, barcode, batch/serial/expiry where relevant, costing, receipts, issues, transfers, returns, purchase approvals and accounting effects are covered. |
| P1 | HR and payroll | PARTIAL | Attendance, leave, overtime, deductions, commissions, statutory rules, payslips, approvals, payment export and finance posting are covered for configured jurisdictions. |
| P1 | Calendar and date inputs | PARTIAL | One reusable component supports Jalali and Gregorian date, month, date range and date-time selection; conversion, leap years and Esfand boundaries are tested; no critical CDN dependency. |
| P2 | ERP application UX | PARTIAL | Real module navigation, permissions, validation, audit history, loading/error/empty states, responsive layouts and accessible reusable components replace ad-hoc form wiring. |
| P2 | Reliability and operations | GAP | PostgreSQL integration/E2E tests, backup and restore drill, migrations rollback strategy, monitoring, alerting, retention and incident runbooks are demonstrated. |

## Parts ↔ ERP event contract

- Transport: versioned HTTPS APIs for synchronous commands; transactional outbox/inbox for asynchronous facts.
- Envelope: immutable `event_id`, `event_type`, `schema_version`, `tenant_id`, `producer`, `occurred_at`, `correlation_id`, optional `causation_id`, and typed `data`.
- Security: HMAC-SHA256 over timestamp plus exact raw body; bounded clock skew; constant-time comparison; secret rotation; no browser exposure.
- Delivery: at-least-once with bounded exponential retry, dead-letter state, replay controls and operator-visible failure reasons.
- Idempotency: unique inbox event ID and payload hash; same ID/same payload is a safe duplicate, same ID/different payload is rejected.
- Data ownership: Parts owns customer credentials, seller storefront, catalogue presentation, checkout and payment-provider callbacks. ERP owns physical stock ledger, reservations, accounting journals, receivables/payables and settlement ledger.
- Reconciliation: scheduled counts and discrepancy reports for catalogue mappings, orders, payment totals, stock availability and seller balances.

## Current verified blockers

1. A prior production deployment log showed that the ERP origin presented the main-site certificate for `erp.partstator.ir`, despite public HTTPS smoke tests passing. Public CDN TLS does not prove origin TLS. The deployment workflow now contains a strict origin SAN assertion; the next deployment must pass it before this item can be accepted.
2. A prior deployment log showed the GitHub production value for `STATOUR_FINANCE_INTEGRATION_SECRET` was empty and the ERP retained an ERP-only secret. Live event delivery is therefore not proven. Configure the same secret in both production environments using the secret manager; never place the value in source code or logs.
3. The current payroll month input is a date-field workaround, not a month picker. It does not satisfy the shared Jalali/Gregorian calendar requirement.

## Evidence log

| Date | Change / evidence | Result |
|---|---|---|
| 2026-12-29 | Added fail-closed origin certificate SAN validation to `.github/workflows/erp-deploy.yml` (commit `ed76829371d2b4e99c3c5605e9f4f82dba3a9a79`). | Awaiting deployment run and origin verification. |

## Change control

For each accepted row, add links to the implementation commit, automated tests, production-like E2E run and (where relevant) deployment evidence. Do not mark a row accepted based only on documentation or a successful CI compile.
