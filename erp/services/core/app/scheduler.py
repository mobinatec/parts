"""Periodic SLA escalation and read-only Parts snapshot staging workers."""
import logging
import os
import time
import uuid

from .database import SessionLocal
from .main import PartsSnapshotSyncInput, escalate_overdue_tasks, sync_parts_snapshot
from .models import Tenant

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO"),
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
logger = logging.getLogger("erp.core-scheduler")
INTERVAL_SECONDS = max(15, int(os.getenv("WORKFLOW_SLA_INTERVAL_SECONDS", "60")))
PARTS_SYNC_INTERVAL_SECONDS = max(300, int(os.getenv("PARTS_SNAPSHOT_SYNC_INTERVAL_SECONDS", "900")))
PARTS_SYNC_MAX_PAGES = max(1, min(10, int(os.getenv("PARTS_SNAPSHOT_SYNC_MAX_PAGES", "3"))))
PARTS_RESOURCES = ("customers", "sellers", "suppliers", "products", "orders", "payments")


def run_once() -> int:
    db = SessionLocal()
    try:
        tasks = escalate_overdue_tasks(db)
        if tasks:
            logger.info("Escalated %s overdue workflow tasks", len(tasks))
        return len(tasks)
    except Exception:
        db.rollback()
        logger.exception("Workflow SLA sweep failed; it will retry on the next interval")
        return 0
    finally:
        db.close()


def run_parts_sync_once() -> int:
    enabled = os.getenv("PARTS_SNAPSHOT_SYNC_ENABLED", "false").strip().lower() in {"1", "true", "yes"}
    tenant_value = os.getenv("PARTS_INTEGRATION_TENANT_ID", "").strip()
    if not enabled:
        return 0
    if not tenant_value or not os.getenv("PARTS_SNAPSHOT_URL", "").strip() or not os.getenv("STATOUR_FINANCE_INTEGRATION_SECRET", "").strip():
        logger.warning("Parts snapshot sync is enabled but tenant, URL or shared HMAC secret is missing")
        return 0
    try:
        tenant_id = uuid.UUID(tenant_value)
    except ValueError:
        logger.error("Parts snapshot sync tenant is not a valid UUID")
        return 0

    try:
        db = SessionLocal()
        try:
            tenant = db.get(Tenant, tenant_id)
            if not tenant or tenant.status != "active":
                logger.error("Parts snapshot sync tenant is not active; staging was skipped")
                return 0
        finally:
            db.close()
    except Exception:
        logger.exception("Could not verify the Parts integration tenant; staging will retry next cycle")
        return 0

    total = 0
    for resource in PARTS_RESOURCES:
        for _ in range(PARTS_SYNC_MAX_PAGES):
            db = SessionLocal()
            try:
                result = sync_parts_snapshot(
                    resource,
                    PartsSnapshotSyncInput(tenant_id=tenant_id, limit=100),
                    {"sub": "system:parts-snapshot-sync"},
                    db,
                )
                total += int(result.get("applied_count", 0))
                if not result.get("has_more"):
                    break
            except Exception as exc:
                db.rollback()
                logger.warning("Parts %s snapshot staging failed (%s); retrying next cycle", resource, type(exc).__name__)
                break
            finally:
                db.close()
    if total:
        logger.info("Staged %s Parts snapshot records across %s resources", total, len(PARTS_RESOURCES))
    return total


def main() -> None:
    logger.info(
        "ERP Core scheduler started; SLA interval=%ss, Parts snapshot interval=%ss",
        INTERVAL_SECONDS, PARTS_SYNC_INTERVAL_SECONDS,
    )
    last_parts_sync = time.monotonic() - PARTS_SYNC_INTERVAL_SECONDS
    while True:
        run_once()
        now = time.monotonic()
        if now - last_parts_sync >= PARTS_SYNC_INTERVAL_SECONDS:
            try:
                run_parts_sync_once()
            except Exception:
                logger.exception("Parts snapshot staging sweep failed; it will retry on the next interval")
            last_parts_sync = now
        time.sleep(INTERVAL_SECONDS)


if __name__ == "__main__":
    main()
