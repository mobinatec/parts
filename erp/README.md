# Statour ERP — Modular Foundation

This directory is an independently deployable ERP platform foundation. It is intentionally isolated from the Parts website deployment.

## Design rules

1. Each bounded context owns its source folder, migrations, runtime and PostgreSQL database.
2. No service reads or writes another service's tables.
3. Cross-module communication uses versioned HTTP APIs and asynchronous domain events.
4. Events are delivered at least once; consumers must be idempotent.
5. The platform is portable: no business rule depends on a Parts domain name, URL, database or deployment path.
6. Existing production services are not changed by this foundation stack.

## Current modules

| Module | Source | Database | Responsibility |
|---|---|---|---|
| Core | services/core | erp_core | Tenant/org registry, membership roles, audit trail and workflow orchestration |
| Finance | services/finance | erp_finance | Tenant-scoped ledger, receivables/payables, settlements, bank reconciliation and signed commerce-event inbox |
| Inventory | services/inventory | erp_inventory | Warehouses, locations, stock operations, procurement receiving and Parts catalog mapping/reservation |
| HR | services/hr | erp_hr | Employees, contracts, attendance, leave, commission review and draft payroll |
| Identity | identity/keycloak (runtime) | erp_identity | Central login, SSO, MFA and federation |
| Authorization | identity/openfga | erp_authorization | Fine-grained tenant/resource authorization |

Each database has a separate PostgreSQL container, named volume, credentials and private network. The application containers receive only their own database URL.

## Central identity foundation

Keycloak and OpenFGA are isolated services with dedicated PostgreSQL databases and private networks. Configure IAM_PUBLIC_URL, IAM_BOOTSTRAP_ADMIN_USERNAME, IAM_BOOTSTRAP_ADMIN_PASSWORD, IAM_DB_PASSWORD, AUTHZ_DB_PASSWORD and OPENFGA_PRESHARED_KEY in the local .env file. The Keycloak endpoint is loopback-only at 127.0.0.1:18140 until a separately reviewed TLS/reverse-proxy route is configured. OpenFGA has no published host port. See docs/identity-architecture.md for tenancy, OIDC, lifecycle and authorization decisions. The Statour realm/client, JWT verification, tenant membership checks, platform tenant registry, tenant role assignments and role-gated module writes are implemented; fine-grained OpenFGA policy enforcement remains a separate authorization milestone.

## Local isolated startup

From this directory:

```bash
cp .env.example .env
# Replace every CHANGE_ME value with a long random secret.
docker compose --env-file .env up -d --build
docker compose --env-file .env ps
```

Local health endpoints:
- Core, Finance, Inventory and HR are private Docker-network services; only the API gateway is intended to expose their APIs.

This stack binds to loopback only. It does not configure Nginx, DNS, TLS or public hostnames. Do not attach it to the production proxy until deployment-specific security and routing are reviewed.

## Data safety

Never use `docker compose down -v` on a data-bearing environment. Database migrations must be versioned and run by the owning service. Backups and restore drills are mandatory before production use.

## Status

This is an executable platform foundation, not a finished ERP. The static web shell, Keycloak realm import and OIDC API gateway are included. Inventory supports tenant-scoped warehouses, locations, items, receipts/issues, transfers, reservations and count adjustments. HR supports employees, contracts, attendance, leave, commission approval and draft payroll with an initial web workspace. Finance is exposed through the authenticated tenant-aware gateway. Parts payment/fulfillment/refund events are signed and durably ingested by Finance; paid order lines are mapped to tenant-scoped ERP inventory items/warehouses and reserved idempotently when mappings exist; supported commerce events are also fanned out into tenant-scoped Core workflow tasks. The ERP shell includes finance, inventory/procurement, HR/payroll, platform administration and workflow workspaces. Remaining work includes statutory payroll, complete supplier procurement/AP lifecycle, product returns and fulfillment/dispatch automation, actual bank payout execution, inventory valuation and accounting integration, fine-grained authorization policies, notification delivery, end-to-end live production verification and operational hardening. Product mappings must be configured by an inventory operator before automatic Parts stock reservation can cover that product.


## First deployment

See [the first-run operator guide](docs/first-run.md) for deployment prerequisites, secure retrieval of the bootstrap Keycloak administrator credential, first platform administrator creation, tenant provisioning and current module limitations.
