# Statour ERP

Independent modular ERP platform for Statour and, later, other organizations. The ERP has its own web application, API gateway, identity realm, service boundaries and PostgreSQL databases. It is not part of the Parts customer-facing frontend.

## Architecture boundaries

- **Core:** organization/tenant registry, memberships, platform administration, audit trail, integration snapshots and workflow tasks.
- **Finance:** double-entry ledger, accounts, journal entries, fiscal periods, business partners, settlements, customer invoices, vendor bills and reconciliation.
- **Inventory:** warehouses, locations, items, stock balances and movements, reservations, purchase orders/receipts, transfers and stock counts.
- **HR:** employees, employment contracts, attendance, leave, commissions, payroll runs and payslips.
- **Identity:** Keycloak realm `statour`, public OIDC client `erp-web`, Authorization Code + PKCE.
- **Authorization:** tenant membership checks at the API gateway and service boundary; OpenFGA is provisioned as a separate authorization service for relationship-based policies as those policies are introduced.
- **Web:** independent Persian RTL application served from `erp/apps/web/public/index.html`.

## Tenant and security model

1. Browser login uses OIDC Authorization Code + PKCE with in-memory refresh-token rotation. Tokens are held in memory, not localStorage.
2. The browser selects an active tenant from `GET /api/v1/me/tenants`.
3. Every module request carries `X-Tenant-ID`; the gateway verifies the JWT and active membership before proxying to the owning service.
4. Module role policy is checked by the gateway (owner/admin/finance/inventory/hr as appropriate); services also scope data by tenant ID.
5. Internal service calls use a separate service token. Parts integration events are HMAC-signed, time-bounded and idempotent.
6. Posted accounting entries are not edited in place; corrections use reversal workflows.
7. Inventory is initially displayed as read-only in the rebuilt workspace. Stator remains the source of truth until an explicitly approved ownership transition.

## Stator integration

The Parts backend exposes signed cursor-based snapshots for customers, sellers, products, orders and payments. The ERP integration adapter stages snapshots, tracks tenant-filtered cursors/runs and mappings, and imports approved partner/product records into the owning ERP modules. A dedicated tenant-authorized order-summary endpoint exposes only operational summary fields to permitted tenant roles and omits customer contact/address data. Signed commerce events are accepted through the gateway and delivered to Finance/Core workflows. Inventory reservation, release and fulfillment commands use the authenticated internal integration bridge.

The rebuilt web workspace currently:
- displays tenant-scoped inventory items, stock, warehouses and the latest 100 read-only stock movements;
- displays Finance journal entries and account counts;
- displays tenant-scoped HR employee records;
- displays tenant-scoped Stator order summaries to owner/admin/finance/inventory/viewer memberships, with customer contact fields omitted;
- provides platform-admin cursor-safe Snapshot sync controls, tenant/membership administration, staged seller/payment visibility and review queues to apply staged Stator products into ERP item mappings (without creating opening stock) and customers/suppliers into Finance business-partner records;
- provides role-gated manual balanced journal posting, explicit immutable journal reversal and HR employee and employment-contract creation, attendance views, leave decisions, marketer commission entry/review and Jalali/Gregorian payroll draft, payslip adjustments and finalization;
- provides platform-admin tenant-filtered audit-event reporting and tenant-scoped Finance trial balance and seller settlement ledger, customer invoice and vendor bill views;
- provides tenant-scoped task listing, self-assigned task creation, assignee/manager status transitions and audit tracking.
- does not fabricate records when an API returns no data or the user lacks the relevant role.

## Local isolated startup

From this directory:

```bash
cp .env.example .env
# Replace all CHANGE_ME values with long random secrets.
docker compose --env-file .env config --quiet
docker compose --env-file .env up -d --build
docker compose --env-file .env ps
```

The compose project has its own service containers, databases, volumes and private networks. Public ingress is not configured by local startup. Production routing must be reviewed separately and must not modify unrelated virtual hosts.

## Development and CI

The isolated CI workflow compiles service code, runs tenant/integration tests, validates the web JavaScript and Compose configuration, checks the identity/authorization assets, and builds the ERP service images. A successful CI run is necessary but not sufficient for production acceptance.

## Production safety gates

- Do not run broad Docker prune commands.
- Do not share or reuse Stator/Codesazan/Forsat database volumes.
- Back up each ERP database and prove restore before production cutover.
- Deploy under a dedicated compose project and dedicated network.
- Modify only ERP-specific Nginx blocks after backup and `nginx -t`.
- Verify ERP health, OIDC login, tenant isolation, module APIs, Stator event replay/idempotency and unaffected health of existing sites.
- No production deployment is authorized by this rebuild branch; merge and deploy only after CI, security review and isolated staging acceptance.

## Current delivery status

This repository contains substantial backend foundations for Core, Finance, Inventory, HR and Parts integration. The rebuilt web workspace is now connected to the existing OIDC and tenant-scoped module APIs. It is still an incremental delivery: automated order-to-invoice/payment reconciliation, settlement funding reconciliation, inventory write-ownership transition and full stock operations, statutory payroll/tax/insurance calculations, maker-checker approval policies, backup/restore drills and isolated staging verification remain acceptance work, not claimed as completed.
