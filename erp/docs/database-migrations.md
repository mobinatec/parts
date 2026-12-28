# Isolated database migrations

Each independently deployable service owns its database and Alembic history:

| Service | Database | Migration root |
|---|---|---|
| Core | erp_core | erp/services/core/migrations |
| Finance | erp_finance | erp/services/finance/migrations |
| Inventory | erp_inventory | erp/services/inventory/migrations |
| HR | erp_hr | erp/services/hr/migrations |

Each service image contains its own alembic.ini and migration environment. The container command runs `alembic upgrade head` before starting Uvicorn, using only that service's DATABASE_URL. Production Compose sets ERP_ENV=production (Finance also receives ENVIRONMENT=production), so the application startup hook does not run SQLAlchemy create_all. Local development and tests retain create_all as a convenience.

## Initial baseline limitation

The first revision in each service is a bootstrap baseline that creates that service's current metadata on a fresh database. It is intentionally non-destructive on downgrade. This is a migration foundation, not a fully reviewed production schema history: before loading production business data, freeze the initial DDL as explicit reviewed operations and validate it against an empty database and a restored snapshot. Every subsequent schema change must be a new service-local revision; do not edit an applied revision. For production rollback, take and verify database backups and use a tested forward-fix or restore plan rather than dropping the baseline.

## Deployment behavior

A service container will not start if its migration command fails. The deployment health gate then fails before the public ERP vhosts are modified. Core, Finance, Inventory and HR have separate database credentials, storage volumes, migration histories and connection strings.
