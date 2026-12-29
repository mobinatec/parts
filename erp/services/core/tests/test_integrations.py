import os

os.environ.setdefault("DATABASE_URL", "sqlite://")
os.environ.setdefault("OIDC_ISSUER", "https://identity.test.invalid/realms/statour")
os.environ.setdefault("ERP_INTERNAL_SERVICE_TOKEN", "test-internal-token")

import uuid
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.main import (
    IntegrationMappingInput,
    parts_integration_status,
    upsert_parts_mapping,
    list_parts_mappings,
    deactivate_parts_mapping,
    IntegrationSyncInput,
    record_parts_sync_run,
)
from app.models import Base, Tenant, AuditEvent, IntegrationMapping


def test_parts_mapping_upsert_is_idempotent_audited_and_tenant_scoped():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    tenant_id = uuid.uuid4()
    claims = {"sub": "platform-admin-subject"}
    with Session(engine) as db:
        db.add(Tenant(id=tenant_id, slug="integration-test", name="Integration Test"))
        db.commit()

        payload = IntegrationMappingInput(
            tenant_id=tenant_id, entity_type="product",
            external_id="parts-product-42", internal_id="erp-item-99",
            metadata={"sku": "OEM-42"},
        )
        created = upsert_parts_mapping(payload, claims, db)
        assert created["external_id"] == "parts-product-42"
        assert created["internal_id"] == "erp-item-99"

        payload.metadata = {"sku": "OEM-42", "verified": True}
        updated = upsert_parts_mapping(payload, claims, db)
        assert updated["id"] == created["id"]
        assert db.scalar(select(IntegrationMapping).where(IntegrationMapping.tenant_id == tenant_id)).metadata_json["verified"] is True

        rows = list_parts_mappings(tenant_id=tenant_id, entity_type="product", _=claims, db=db)
        assert len(rows) == 1
        assert rows[0]["metadata"]["verified"] is True

        deactivated = deactivate_parts_mapping(uuid.UUID(created["id"]), claims, db)
        assert deactivated["deactivated"] is True
        audit = db.scalars(select(AuditEvent).where(AuditEvent.tenant_id == tenant_id)).all()
        assert [x.action for x in audit] == [
            "integration.mapping.upserted",
            "integration.mapping.upserted",
            "integration.mapping.deactivated",
        ]


def test_parts_mapping_rejects_reusing_an_internal_record():
    from fastapi import HTTPException
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    tenant_id = uuid.uuid4()
    claims = {"sub": "platform-admin-subject"}
    with Session(engine) as db:
        db.add(Tenant(id=tenant_id, slug="mapping-conflict", name="Mapping Conflict"))
        db.commit()
        first = IntegrationMappingInput(
            tenant_id=tenant_id, entity_type="product",
            external_id="parts-product-a", internal_id="erp-item-a",
        )
        second = IntegrationMappingInput(
            tenant_id=tenant_id, entity_type="product",
            external_id="parts-product-b", internal_id="erp-item-a",
        )
        upsert_parts_mapping(first, claims, db)
        try:
            upsert_parts_mapping(second, claims, db)
            assert False, "internal mapping conflict should be rejected"
        except HTTPException as error:
            assert error.status_code == 409



def test_parts_sync_checkpoint_advances_only_after_clean_page():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    tenant_id = uuid.uuid4()
    with Session(engine) as db:
        db.add(Tenant(id=tenant_id, slug="sync-cursor-test", name="Sync Cursor Test"))
        db.commit()

        success = record_parts_sync_run(
            IntegrationSyncInput(
                tenant_id=tenant_id, resource="products", cursor_before=0, cursor_after=250,
                fetched_count=250, applied_count=250, failed_count=0, status="succeeded",
            ),
            x_erp_service_token=os.environ["ERP_INTERNAL_SERVICE_TOKEN"], db=db,
        )
        assert success["cursor"] == 250

        partial = record_parts_sync_run(
            IntegrationSyncInput(
                tenant_id=tenant_id, resource="products", cursor_before=250, cursor_after=500,
                fetched_count=250, applied_count=248, failed_count=2, status="partial",
                error_summary="2 SKU mappings require review",
            ),
            x_erp_service_token=os.environ["ERP_INTERNAL_SERVICE_TOKEN"], db=db,
        )
        assert partial["cursor"] == 250

        status = parts_integration_status(_={"sub": "platform-admin"}, db=db)
        product_state = next(x for x in status["sync_states"] if x["tenant_id"] == str(tenant_id))
        assert product_state["cursor"] == 250
        assert product_state["status"] == "partial"
        assert len([x for x in status["recent_runs"] if x["tenant_id"] == str(tenant_id)]) == 2


def test_integration_status_never_exposes_secret_values(monkeypatch):
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    monkeypatch.setenv("STATOUR_FINANCE_INTEGRATION_SECRET", "must-never-be-returned")
    monkeypatch.setenv("PARTS_INTEGRATION_TENANT_ID", "tenant-configured")
    monkeypatch.setenv("PARTS_STOCK_PROJECTION_ENABLED", "true")
    monkeypatch.setenv("PARTS_STOCK_PROJECTION_URL", "https://api.partstator.ir/internal/stock")
    with Session(engine) as db:
        status = parts_integration_status(_={"sub": "platform-admin"}, db=db)
    assert status["secret_configured"] is True
    assert status["tenant_configured"] is True
    assert status["stock_projection_enabled"] is True
    assert status["stock_projection_target_configured"] is True
    assert "must-never-be-returned" not in repr(status)
    assert "tenant-configured" not in repr(status)
