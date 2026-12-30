import os

os.environ.setdefault("DATABASE_URL", "sqlite://")
os.environ.setdefault("OIDC_ISSUER", "https://identity.test.invalid/realms/statour")
os.environ.setdefault("ERP_INTERNAL_SERVICE_TOKEN", "test-internal-token")

import uuid
import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import Base, Tenant, TenantMembership, WorkflowTask
from app.main import PartsCommerceEvent, escalate_overdue_tasks, resolve_parts_workflow_assignee, list_tenant_members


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


def test_overdue_workflow_tasks_escalate_once_and_write_audit():
    from datetime import datetime, timedelta, timezone
    from app.models import AuditEvent

    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    tenant_id = uuid.uuid4()
    now = datetime.now(timezone.utc)
    with Session(engine) as db:
        db.add(Tenant(id=tenant_id, slug="sla-tenant", name="SLA Tenant"))
        db.flush()
        task = WorkflowTask(tenant_id=tenant_id, title="Prepare paid order", description="",
            priority="high", status="open", created_by="system",
            due_at=now - timedelta(minutes=5), source_system="parts", source_ref="parts-payment-sla-1")
        db.add(task)
        db.commit()
        escalated = escalate_overdue_tasks(db, now=now)
        assert [row.id for row in escalated] == [task.id]
        db.refresh(task)
        assert task.priority == "urgent"
        assert task.escalated_at.replace(tzinfo=timezone.utc) == now
        assert escalate_overdue_tasks(db, now=now + timedelta(hours=1)) == []
        assert db.query(AuditEvent).filter_by(action="workflow.task.sla_escalated").count() == 1


def test_parts_workflow_tasks_route_to_tenant_role_owners():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    tenant_id = uuid.uuid4()
    with Session(engine) as db:
        db.add(Tenant(id=tenant_id, slug="routing-tenant", name="Routing Tenant"))
        db.flush()
        db.add_all([
            TenantMembership(tenant_id=tenant_id, subject="inventory-user-001", role="inventory", active=True),
            TenantMembership(tenant_id=tenant_id, subject="finance-user-001", role="finance", active=True),
            TenantMembership(tenant_id=tenant_id, subject="admin-user-001", role="admin", active=True),
        ])
        db.commit()
        assert resolve_parts_workflow_assignee(db, tenant_id, "commerce.payment.confirmed") == "inventory-user-001"
        assert resolve_parts_workflow_assignee(db, tenant_id, "commerce.order.fulfilled") == "finance-user-001"
        assert resolve_parts_workflow_assignee(db, tenant_id, "commerce.payment.refunded") == "finance-user-001"
        assert resolve_parts_workflow_assignee(db, uuid.uuid4(), "commerce.payment.confirmed") is None


def test_platform_member_directory_exposes_tenant_roles_and_active_state():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    tenant_id = uuid.uuid4()
    with Session(engine) as db:
        db.add(Tenant(id=tenant_id, slug="member-directory", name="Member Directory"))
        db.flush()
        db.add_all([
            TenantMembership(tenant_id=tenant_id, subject="inventory-subject-001", role="inventory", active=True),
            TenantMembership(tenant_id=tenant_id, subject="finance-subject-001", role="finance", active=True),
            TenantMembership(tenant_id=tenant_id, subject="viewer-subject-001", role="viewer", active=False),
        ])
        db.commit()
        rows = list_tenant_members(tenant_id, {}, db)
        assert [(row["role"], row["active"]) for row in rows] == [
            ("finance", True), ("inventory", True), ("viewer", False)
        ]
        assert {row["subject"] for row in rows} == {
            "finance-subject-001", "inventory-subject-001", "viewer-subject-001"
        }


def test_parts_snapshot_scheduler_stages_all_resources_when_enabled(monkeypatch):
    from types import SimpleNamespace
    from app import scheduler

    tenant_id = str(uuid.uuid4())
    monkeypatch.setenv("PARTS_SNAPSHOT_SYNC_ENABLED", "true")
    monkeypatch.setenv("PARTS_INTEGRATION_TENANT_ID", tenant_id)
    monkeypatch.setenv("PARTS_SNAPSHOT_URL", "https://parts.test/api/v1/integrations/erp/snapshot")
    monkeypatch.setenv("STATOUR_FINANCE_INTEGRATION_SECRET", "x" * 48)
    calls = []

    class FakeSession:
        def get(self, model, key):
            return SimpleNamespace(status="active")

        def close(self):
            pass

        def rollback(self):
            pass

    monkeypatch.setattr(scheduler, "SessionLocal", FakeSession)
    monkeypatch.setattr(
        scheduler,
        "sync_parts_snapshot",
        lambda resource, payload, claims, db: calls.append(resource) or {
            "applied_count": 1, "has_more": False
        },
    )
    assert scheduler.run_parts_sync_once() == len(scheduler.PARTS_RESOURCES)
    assert calls == list(scheduler.PARTS_RESOURCES)
