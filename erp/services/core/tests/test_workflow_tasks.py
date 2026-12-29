import os

os.environ.setdefault("DATABASE_URL", "sqlite://")
os.environ.setdefault("OIDC_ISSUER", "https://identity.test.invalid/realms/statour")
os.environ.setdefault("ERP_INTERNAL_SERVICE_TOKEN", "test-internal-token")

import uuid
import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import Base, Tenant, WorkflowTask
from app.main import PartsCommerceEvent


def test_workflow_tasks_are_tenant_scoped_and_source_idempotent():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    tenant_a, tenant_b = uuid.uuid4(), uuid.uuid4()
    with Session(engine) as db:
        db.add_all([
            Tenant(id=tenant_a, slug="tenant-a", name="Tenant A"),
            Tenant(id=tenant_b, slug="tenant-b", name="Tenant B"),
        ])
        db.flush()
        task = WorkflowTask(
            tenant_id=tenant_a, title="Review supplier invoice",
            description="Check invoice against purchase order",
            priority="high", status="open", created_by="operator-sub",
            source_system="procurement", source_ref="invoice-1001",
        )
        db.add(task)
        db.commit()
        assert db.scalars(select(WorkflowTask).where(WorkflowTask.tenant_id == tenant_a)).all() == [task]
        assert db.scalars(select(WorkflowTask).where(WorkflowTask.tenant_id == tenant_b)).all() == []
        duplicate = WorkflowTask(
            tenant_id=tenant_a, title="Duplicate event", description="",
            priority="normal", status="open", created_by="system",
            source_system="procurement", source_ref="invoice-1001",
        )
        db.add(duplicate)
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()



def test_parts_commerce_event_contract_accepts_supported_lifecycle_events():
    base = {
        "event_id": "parts-payment-1001",
        "tenant_id": str(uuid.uuid4()),
        "order_id": 1001,
        "amount_minor": 125000,
        "currency": "IRR",
    }
    for event_type in (
        "commerce.payment.confirmed",
        "commerce.payment.refunded",
        "commerce.order.fulfilled",
    ):
        event = PartsCommerceEvent(**base, event_type=event_type)
        assert event.event_type == event_type


def test_parts_commerce_event_contract_rejects_unknown_event_types():
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        PartsCommerceEvent(
            event_id="parts-event-1001",
            event_type="commerce.order.created",
            tenant_id=str(uuid.uuid4()),
            order_id=1001,
        )
