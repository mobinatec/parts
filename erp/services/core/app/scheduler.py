"""Periodic SLA escalation worker for the Core workflow task engine."""
import logging
import os
import time

from .database import SessionLocal
from .main import escalate_overdue_tasks

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO"),
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
logger = logging.getLogger("erp.workflow-sla")
INTERVAL_SECONDS = max(15, int(os.getenv("WORKFLOW_SLA_INTERVAL_SECONDS", "60")))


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


def main() -> None:
    logger.info("Workflow SLA scheduler started; interval=%ss", INTERVAL_SECONDS)
    while True:
        run_once()
        time.sleep(INTERVAL_SECONDS)


if __name__ == "__main__":
    main()
