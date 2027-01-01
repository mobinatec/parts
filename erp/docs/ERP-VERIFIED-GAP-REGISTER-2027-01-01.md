# Statour ERP — Verified Gap Register (2027-01-01)

## Scope

Read-only review of the current `main` branch at `6260e250484c39aae5b16cca40c007b344bd2b11`. This register distinguishes source-code evidence from production acceptance. No production host, database, volume, DNS record, shared Nginx configuration, or running service was changed during this review.

## Findings verified in source

| Priority | Area | Finding | Required completion evidence |
|---|---|---|---|
| P0 | Parts integration | Snapshot ingestion is a staging workflow. Applying staged customers/suppliers/products exists, but staged sellers, orders and payments are not yet fully applied into their owning domain workflows. The integration document explicitly says the live end-to-end workflow is incomplete. | Controlled production sync with non-zero fetched counts, advancing cursors, mapping/review outcomes, replay safety and source-to-ERP reconciliation. |
| P0 | Finance events | Signed/idempotent payment ingress and accounting primitives exist, but production delivery/reconciliation is not proven. Finance deployment docs specify matching HMAC secret and tenant configuration as prerequisites. | Verify configuration without revealing values; send controlled payment, fulfillment and refund test events; reconcile inbox rows to balanced journals and source transactions. |
| P0 | Inventory authority | ERP has stock ledger, reservations, release and fulfillment code. Parts reservation and stock-projection flags are deliberately disabled until SKU mappings, opening balances, warehouse and tenant are reconciled. | Reconcile a controlled SKU/warehouse cohort, then reservation → cancellation/fulfillment → projection round-trip and duplicate/concurrency tests before enabling flags. |
| P1 | Calendar | A React-based picker exists at `erp/apps/web/calendar/date-picker.jsx`, but the production web Dockerfile copies only `public/`; the HTML loads only `/app.js`; no React bundle or picker script is loaded. The CI currently asserts that the web Dockerfile does not include `react-multi-date-picker`. The current HR form still uses native `input type="date"` controls. Therefore the dual Jalali/Gregorian picker is not integrated into the production UI. | Ship one self-contained, reusable calendar component and use it for date, month, range and date-time fields; test conversion, leap years, Esfand boundaries, keyboard access and persisted ISO values. |
| P1 | Finance completeness | Double-entry journals, receivables/payables, settlement primitives and reports exist, but contract-driven settlement calculation, period locks, tax packs, actual payment execution and cross-module posting remain listed as gaps. | End-to-end order/payment/fulfillment/refund/settlement lifecycle with reconciliation and period-close tests. |
| P1 | HR/payroll | Employee, contract, attendance, leave, commission and payroll draft/finalization foundations exist. Statutory tax/social-insurance rules, shifts, deductions, advances and finance posting remain incomplete. | Explicit jurisdiction configuration and tested payroll calculations, approval, payslip, payment export and balanced finance posting. |
| P1 | Identity and tenancy | OIDC, tenant selection and server-side membership checks exist. Cross-product identity federation, lifecycle provisioning/offboarding and complete role synchronization remain acceptance work. | Existing Stator account SSO/provisioning, role-change and offboarding tests, refresh/logout and cross-tenant denial tests. |
| P2 | User experience | The web app is a static single-page workspace with real API calls and role-gated sections, but it is not yet a mature design system. Reusable components, guided flows, accessibility and comprehensive responsive interaction coverage remain incomplete. | Approved visual system, reusable form/table/dialog/date components, accessible interaction tests and task-based usability acceptance. |
| P0 | Operational resilience | Existing CI compiles code and runs selected service tests. Repository docs still identify backup/restore drills, production observability, alerting and incident procedures as incomplete. | Successful isolated restore drill for every ERP database, migration rollback evidence, service dashboards, actionable alerts and runbooks. |

## Delivery order

1. Prove the current production integration state: snapshot counts/cursors, event delivery, tenant mapping and secret readiness. Do not enable stock reservation or projection flags as part of diagnosis.
2. Integrate and test the shared Jalali/Gregorian calendar across every ERP date/month/range input.
3. Close the real commerce-to-finance lifecycle: payment, fulfillment, refund, invoice, seller payable, settlement and reconciliation.
4. Complete inventory mapping and a limited-cohort ownership transition with reversible feature flags.
5. Complete organization, role, identity lifecycle and audit coverage.
6. Complete HR/payroll jurisdiction rules and finance posting.
7. Deliver the mature UX system and guided workflows.
8. Prove restore, observability, security and operational readiness.

## Safety and acceptance rules

- ERP-only paths and services may change; do not modify the Parts app deployment behavior or unrelated Nginx virtual hosts.
- No destructive database or Docker-volume operations.
- No fabricated production records or assumed mappings.
- Keep inventory reservation/projection disabled until the documented acceptance gate passes.
- A green CI or healthy container is not a business acceptance result.
- Every accepted capability must link code, automated tests, production-like scenario evidence and deployment verification.
