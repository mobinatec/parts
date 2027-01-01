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
    my_parts_orders,
    upsert_parts_mapping,
    list_parts_mappings,
    deactivate_parts_mapping,
    sync_parts_snapshot,
    PartsSnapshotSyncInput,
    list_parts_snapshot_records,
    apply_parts_product_record,
    apply_parts_partner_record,
    apply_parts_order_record,
)
from app.models import Base, Tenant, AuditEvent, IntegrationMapping, IntegrationSnapshotRecord, IntegrationSyncRun, IntegrationSyncState, TenantMembership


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


def test_integration_status_reports_per_entity_staged_and_mapped_counts():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    tenant_id = uuid.uuid4()
    with Session(engine) as db:
        db.add(Tenant(id=tenant_id, slug="integration-counts", name="Integration Counts"))
        db.flush()
        db.add_all([
            IntegrationSnapshotRecord(tenant_id=tenant_id, source_system="parts", entity_type="product",
                                      external_id="p-1", source_cursor=1, payload={}, status="staged"),
            IntegrationSnapshotRecord(tenant_id=tenant_id, source_system="parts", entity_type="product",
                                      external_id="p-2", source_cursor=2, payload={}, status="mapped"),
            IntegrationSnapshotRecord(tenant_id=tenant_id, source_system="parts", entity_type="customer",
                                      external_id="c-1", source_cursor=1, payload={}, status="mapped"),
            IntegrationSnapshotRecord(tenant_id=uuid.uuid4(), source_system="parts", entity_type="product",
                                      external_id="other-tenant", source_cursor=3, payload={}, status="staged"),
        ])
        db.commit()
        status = parts_integration_status(tenant_id=tenant_id, _={"sub": "platform-admin"}, db=db)
    counts = {(row["entity_type"], row["status"]): row["count"] for row in status["record_counts"]}
    assert counts == {("customer", "mapped"): 1, ("product", "mapped"): 1, ("product", "staged"): 1}
    assert status["staged_records"] == 1


def test_integration_status_never_exposes_secret_values(monkeypatch):
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    monkeypatch.setenv("STATOUR_FINANCE_INTEGRATION_SECRET", "must-never-be-returned")
    configured_tenant = str(uuid.uuid4())
    monkeypatch.setenv("PARTS_INTEGRATION_TENANT_ID", configured_tenant)
    monkeypatch.setenv("PARTS_STOCK_PROJECTION_ENABLED", "true")
    monkeypatch.setenv("PARTS_STOCK_PROJECTION_URL", "https://api.partstator.ir/internal/stock")
    monkeypatch.setenv("PARTS_SNAPSHOT_URL", "https://api.partstator.ir/integrations/erp/snapshot")
    monkeypatch.setenv("INVENTORY_API_URL", "http://inventory-api:8000")
    with Session(engine) as db:
        status = parts_integration_status(tenant_id=uuid.UUID(configured_tenant),
                                           _={"sub": "platform-admin"}, db=db)
    assert status["secret_configured"] is True
    assert status["tenant_configured"] is True
    assert status["selected_tenant_matches"] is True
    assert status["stock_projection_enabled"] is True
    assert status["stock_projection_target_configured"] is True
    assert status["snapshot_source_configured"] is True
    assert status["inventory_product_import_configured"] is True
    assert "must-never-be-returned" not in repr(status)
    assert "tenant-configured" not in repr(status)


def test_parts_snapshot_import_is_idempotent_and_advances_resource_cursor(monkeypatch):
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    tenant_id = uuid.uuid4()
    claims = {"sub": "platform-admin-subject"}
    monkeypatch.setenv("PARTS_INTEGRATION_TENANT_ID", str(tenant_id))
    monkeypatch.setenv("PARTS_SNAPSHOT_URL", "https://parts.test.invalid/integrations/erp/snapshot")
    monkeypatch.setenv("STATOUR_FINANCE_INTEGRATION_SECRET", "test-shared-secret")
    from app import main as core_main
    calls = []
    def fake_snapshot(resource, after_id, limit):
        calls.append((resource, after_id, limit))
        return {"items": [
            {"external_id": "101", "sku": "OEM-101", "name": "Brake pad", "is_active": True},
            {"external_id": "102", "sku": "OEM-102", "name": "Oil filter", "is_active": True},
        ], "next_after_id": 102, "has_more": False}
    monkeypatch.setattr(core_main, "_parts_snapshot", fake_snapshot)

    with Session(engine) as db:
        db.add(Tenant(id=tenant_id, slug="parts-snapshot-test", name="Parts Snapshot Test"))
        db.commit()
        first = sync_parts_snapshot("products", PartsSnapshotSyncInput(tenant_id=tenant_id, limit=100), claims, db)
        second = sync_parts_snapshot("products", PartsSnapshotSyncInput(tenant_id=tenant_id, limit=100), claims, db)
        refreshed = sync_parts_snapshot("products", PartsSnapshotSyncInput(
            tenant_id=tenant_id, limit=100, reset_cursor=True), claims, db)
        records = list_parts_snapshot_records(tenant_id=tenant_id, entity_type="product", status="staged",
                                              limit=100, _=claims, db=db)
        assert first["applied_count"] == 2 and first["cursor_after"] == 102
        assert second["applied_count"] == 2 and second["cursor_before"] == 102
        assert refreshed["applied_count"] == 2 and refreshed["cursor_before"] == 0
        assert len(records) == 2
        assert db.query(IntegrationSnapshotRecord).filter_by(tenant_id=tenant_id).count() == 2
        assert db.query(IntegrationSyncRun).filter_by(tenant_id=tenant_id, status="succeeded").count() == 3
        assert calls == [("products", 0, 100), ("products", 102, 100), ("products", 0, 100)]
        mapped = upsert_parts_mapping(IntegrationMappingInput(
            tenant_id=tenant_id, entity_type="product", external_id="101", internal_id="erp-item-101",
            metadata={"sku": "OEM-101"},
        ), claims, db)
        record = db.scalar(select(IntegrationSnapshotRecord).where(
            IntegrationSnapshotRecord.tenant_id == tenant_id,
            IntegrationSnapshotRecord.external_id == "101",
        ))
        assert mapped["status"] == "active" and record.status == "mapped"
        deactivate_parts_mapping(uuid.UUID(mapped["id"]), claims, db)
        assert record.status == "staged"


def test_parts_snapshot_import_rejects_unconfigured_or_wrong_tenant(monkeypatch):
    from fastapi import HTTPException
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    tenant_id = uuid.uuid4()
    monkeypatch.setenv("PARTS_INTEGRATION_TENANT_ID", str(uuid.uuid4()))
    with Session(engine) as db:
        db.add(Tenant(id=tenant_id, slug="parts-wrong-tenant", name="Wrong Tenant"))
        db.commit()
        try:
            sync_parts_snapshot("customers", PartsSnapshotSyncInput(tenant_id=tenant_id), {"sub": "admin"}, db)
            assert False, "tenant mismatch must fail closed"
        except HTTPException as error:
            assert error.status_code == 409


def test_parts_snapshot_request_uses_exact_raw_body_hmac(monkeypatch):
    import hashlib
    import hmac
    import httpx
    from app import main as core_main

    secret = "shared-parts-erp-test-secret"
    monkeypatch.setenv("PARTS_SNAPSHOT_URL", "https://parts.test.invalid/integrations/erp/snapshot")
    monkeypatch.setenv("STATOUR_FINANCE_INTEGRATION_SECRET", secret)
    received = []
    def handler(request):
        timestamp = request.headers["X-Statour-Timestamp"]
        expected = hmac.new(secret.encode(), timestamp.encode("ascii") + b"." + request.content,
                            hashlib.sha256).hexdigest()
        assert hmac.compare_digest(request.headers["X-Statour-Signature"], expected)
        received.append(request)
        return httpx.Response(200, json={"items": [], "next_after_id": 7, "has_more": False})

    original_client = httpx.Client
    monkeypatch.setattr(core_main.httpx, "Client", lambda **kwargs: original_client(
        transport=httpx.MockTransport(handler), **kwargs))
    result = core_main._parts_snapshot("customers", 7, 25)
    assert result["next_after_id"] == 7
    assert len(received) == 1
    assert received[0].url.host == "parts.test.invalid"


def test_apply_staged_parts_product_creates_inventory_item_and_mapping(monkeypatch):
    import httpx
    from app import main as core_main
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    tenant_id = uuid.uuid4()
    record_id = uuid.uuid4()
    item_id = uuid.uuid4()
    claims = {"sub": "platform-admin-subject"}
    monkeypatch.setenv("PARTS_INTEGRATION_TENANT_ID", str(tenant_id))
    monkeypatch.setenv("INVENTORY_API_URL", "http://inventory-api:8000")
    monkeypatch.setenv("ERP_INTERNAL_SERVICE_TOKEN", "internal-test-token")
    received = []
    def handler(request):
        assert request.headers["X-Tenant-ID"] == str(tenant_id)
        assert request.headers["X-ERP-Service-Token"] == "internal-test-token"
        body = __import__("json").loads(request.content)
        received.append(body)
        return httpx.Response(201, json={"item_id": str(item_id), "sku": body["sku"],
                                         "created": not body["update_existing"]})
    original_client = httpx.Client
    monkeypatch.setattr(core_main.httpx, "Client", lambda **kwargs: original_client(
        transport=httpx.MockTransport(handler), **kwargs))

    with Session(engine) as db:
        db.add(Tenant(id=tenant_id, slug="parts-product-apply", name="Parts Product Apply"))
        record = IntegrationSnapshotRecord(
            id=record_id, tenant_id=tenant_id, source_system="parts", entity_type="product",
            external_id="parts-product-42", source_cursor=42,
            payload={"external_id": "parts-product-42", "sku": "OEM-42", "name": "Brake pad",
                     "unit": "piece", "is_active": True}, status="staged",
        )
        db.add(record)
        db.commit()
        first = apply_parts_product_record(record_id, claims, db)
        assert first["internal_id"] == str(item_id) and first["created"] is True
        mapping = db.scalar(select(IntegrationMapping).where(
            IntegrationMapping.tenant_id == tenant_id, IntegrationMapping.external_id == "parts-product-42"))
        assert mapping and mapping.internal_id == str(item_id) and mapping.status == "active"
        assert record.status == "mapped"
        second = apply_parts_product_record(record_id, claims, db)
        assert second["created"] is False
        assert received[1]["update_existing"] is True
        assert received[1]["expected_item_id"] == str(item_id)
        record.payload = {**record.payload, "sku": "OEM-42-CHANGED"}
        try:
            apply_parts_product_record(record_id, claims, db)
            assert False, "SKU changes must require explicit remapping"
        except Exception as error:
            from fastapi import HTTPException
            assert isinstance(error, HTTPException) and error.status_code == 409
        assert len(received) == 2


def test_apply_staged_parts_customer_into_finance_and_create_mapping(monkeypatch):
    import httpx
    from app import main as core_main
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    tenant_id = uuid.uuid4()
    record_id = uuid.uuid4()
    partner_id = uuid.uuid4()
    claims = {"sub": "platform-admin-subject"}
    monkeypatch.setenv("PARTS_INTEGRATION_TENANT_ID", str(tenant_id))
    monkeypatch.setenv("FINANCE_API_URL", "http://finance-api:8000")
    monkeypatch.setenv("ERP_INTERNAL_SERVICE_TOKEN", "internal-finance-test-token")
    received = []
    def handler(request):
        assert request.headers["X-Tenant-ID"] == str(tenant_id)
        assert request.headers["X-ERP-Service-Token"] == "internal-finance-test-token"
        body = __import__("json").loads(request.content)
        received.append(body)
        return httpx.Response(201, json={"partner_id": str(partner_id), "created": len(received) == 1})
    original_client = httpx.Client
    monkeypatch.setattr(core_main.httpx, "Client", lambda **kwargs: original_client(
        transport=httpx.MockTransport(handler), **kwargs))
    with Session(engine) as db:
        db.add(Tenant(id=tenant_id, slug="parts-customer-apply", name="Parts Customer Apply"))
        record = IntegrationSnapshotRecord(
            id=record_id, tenant_id=tenant_id, source_system="parts", entity_type="customer",
            external_id="parts-customer-500", source_cursor=500,
            payload={"external_id": "parts-customer-500", "name": "Customer 500",
                     "company_name": "Acme", "phone": "09120000000",
                     "email": "buyer@example.test", "city": "Tehran", "is_active": True},
            status="staged",
        )
        db.add(record)
        db.commit()
        first = apply_parts_partner_record(record_id, claims, db)
        assert first["internal_id"] == str(partner_id) and first["created"] is True
        mapping = db.scalar(select(IntegrationMapping).where(
            IntegrationMapping.tenant_id == tenant_id,
            IntegrationMapping.external_id == "parts-customer-500",
        ))
        assert mapping and mapping.internal_id == str(partner_id) and mapping.status == "active"
        assert record.status == "mapped"
        second = apply_parts_partner_record(record_id, claims, db)
        assert second["created"] is False
        assert received[0]["partner_type"] == "customer"
        assert received[0]["company_name"] == "Acme"
        ignored_id = uuid.uuid4()
        db.add(IntegrationSnapshotRecord(
            id=ignored_id, tenant_id=tenant_id, source_system="parts", entity_type="supplier",
            external_id="parts-supplier-ignored", source_cursor=501,
            payload={"name": "Ignored Supplier"}, status="ignored",
        ))
        db.commit()
        from fastapi import HTTPException
        try:
            apply_parts_partner_record(ignored_id, claims, db)
            assert False, "ignored partner snapshots must not be applied"
        except HTTPException as error:
            assert error.status_code == 409
        assert len(received) == 2


def test_integration_status_is_scoped_to_selected_tenant():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    tenant_a, tenant_b = uuid.uuid4(), uuid.uuid4()
    with Session(engine) as db:
        db.add_all([
            Tenant(id=tenant_a, slug="tenant-a", name="Tenant A"),
            Tenant(id=tenant_b, slug="tenant-b", name="Tenant B"),
        ])
        db.flush()
        db.add_all([
            IntegrationSyncState(tenant_id=tenant_a, resource="orders", status="succeeded", cursor=10),
            IntegrationSyncState(tenant_id=tenant_b, resource="payments", status="failed", cursor=20),
            IntegrationSyncRun(tenant_id=tenant_a, resource="orders", status="succeeded", fetched_count=10),
            IntegrationSyncRun(tenant_id=tenant_b, resource="payments", status="failed", failed_count=2),
            IntegrationSnapshotRecord(tenant_id=tenant_a, entity_type="order", external_id="order-a", payload={"total": "100"}, status="staged"),
            IntegrationSnapshotRecord(tenant_id=tenant_b, entity_type="order", external_id="order-b", payload={"total": "200"}, status="staged"),
        ])
        db.commit()
        status = parts_integration_status(tenant_id=tenant_a, _={"sub": "platform-admin"}, db=db)
    assert [x["resource"] for x in status["sync_states"]] == ["orders"]
    assert len(status["recent_runs"]) == 1
    assert status["recent_runs"][0]["tenant_id"] == str(tenant_a)
    assert status["staged_records"] == 1


def test_parts_order_summaries_require_tenant_role_and_omit_customer_pii():
    from fastapi import HTTPException
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    tenant_a, tenant_b = uuid.uuid4(), uuid.uuid4()
    with Session(engine) as db:
        db.add_all([
            Tenant(id=tenant_a, slug="orders-tenant-a", name="Orders Tenant A"),
            Tenant(id=tenant_b, slug="orders-tenant-b", name="Orders Tenant B"),
        ])
        db.flush()
        db.add_all([
            TenantMembership(tenant_id=tenant_a, subject="finance-user-subject", role="finance", active=True),
            TenantMembership(tenant_id=tenant_a, subject="member-user-subject", role="member", active=True),
            TenantMembership(tenant_id=tenant_b, subject="other-user-subject", role="finance", active=True),
            IntegrationSnapshotRecord(
                tenant_id=tenant_a, entity_type="order", external_id="parts-order-101",
                payload={"status": "PAID", "payment_status": "SUCCESS", "total": "125000",
                         "shipping_phone": "private-phone", "items": [{"sku": "SKU-1"}]},
                status="staged",
            ),
            IntegrationSnapshotRecord(
                tenant_id=tenant_b, entity_type="order", external_id="parts-order-202",
                payload={"status": "NEW", "payment_status": "PENDING", "total": "99000"},
                status="staged",
            ),
        ])
        db.commit()
        rows = my_parts_orders(tenant_id=tenant_a, claims={"sub": "finance-user-subject"}, db=db)
        assert len(rows) == 1
        assert rows[0]["external_id"] == "parts-order-101"
        assert rows[0]["items_count"] == 1
        assert rows[0]["items"][0]["sku"] == "SKU-1"
        assert "shipping_phone" not in repr(rows)
        try:
            my_parts_orders(tenant_id=tenant_a, claims={"sub": "member-user-subject"}, db=db)
            assert False, "non-authorized tenant role must be rejected"
        except HTTPException as error:
            assert error.status_code == 403


def test_apply_staged_parts_order_creates_idempotent_draft_invoice(monkeypatch):
    import httpx
    from app import main as core_main
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    tenant_id, record_id = uuid.uuid4(), uuid.uuid4()
    claims = {"sub": "platform-admin-subject"}
    monkeypatch.setenv("PARTS_INTEGRATION_TENANT_ID", str(tenant_id))
    monkeypatch.setenv("PARTS_ORDER_AMOUNT_MULTIPLIER", "10")
    monkeypatch.setenv("PARTS_ORDER_CURRENCY", "IRR")
    monkeypatch.setenv("PARTS_AR_ACCOUNT_CODE", "1100")
    monkeypatch.setenv("PARTS_REVENUE_ACCOUNT_CODE", "4100")
    monkeypatch.setenv("FINANCE_API_URL", "http://finance-api:8000")
    monkeypatch.setenv("ERP_INTERNAL_SERVICE_TOKEN", "order-invoice-test-token")
    received = []
    invoice_id = 731
    def handler(request):
        assert request.url.path == "/internal/v1/integrations/parts/orders/invoices"
        assert request.headers["X-Tenant-ID"] == str(tenant_id)
        assert request.headers["X-ERP-Service-Token"] == "order-invoice-test-token"
        body = __import__("json").loads(request.content)
        received.append(body)
        return httpx.Response(201, json={"id": invoice_id, "status": "DRAFT", "duplicate": len(received) > 1})
    original_client = httpx.Client
    monkeypatch.setattr(core_main.httpx, "Client", lambda **kwargs: original_client(
        transport=httpx.MockTransport(handler), **kwargs))
    with Session(engine) as db:
        db.add(Tenant(id=tenant_id, slug="parts-order-invoice", name="Parts Order Invoice"))
        db.add(IntegrationMapping(
            tenant_id=tenant_id, source_system="parts", entity_type="customer",
            external_id="cust-501", internal_id="finance-partner-501", status="active",
        ))
        db.add(IntegrationSnapshotRecord(
            id=record_id, tenant_id=tenant_id, source_system="parts", entity_type="order",
            external_id="order-501", source_cursor=501,
            payload={"external_id": "order-501", "customer_external_id": "cust-501",
                     "total": "125000", "status": "PAID", "payment_status": "SUCCESS",
                     "created_at": "2026-12-20T10:30:00+03:30"},
            status="staged",
        ))
        db.commit()
        first = apply_parts_order_record(record_id, claims, db)
        assert first["internal_id"] == str(invoice_id)
        assert first["invoice_status"] == "DRAFT"
        assert first["amount_minor"] == 1_250_000
        assert received[0]["customer_external_id"] == "cust-501"
        assert received[0]["invoice_number"] == "ST-order-501"
        mapping = db.scalar(select(IntegrationMapping).where(
            IntegrationMapping.tenant_id == tenant_id,
            IntegrationMapping.entity_type == "order",
            IntegrationMapping.external_id == "order-501",
        ))
        assert mapping and mapping.internal_id == str(invoice_id)
        record = db.get(IntegrationSnapshotRecord, record_id)
        assert record.status == "applied"
        second = apply_parts_order_record(record_id, claims, db)
        assert second["duplicate"] is True
        assert len(received) == 1
        assert db.query(AuditEvent).filter_by(
            tenant_id=tenant_id, action="integration.order.invoiced"
        ).count() == 1


def test_apply_parts_order_fails_closed_for_wrong_tenant_and_missing_customer_mapping(monkeypatch):
    from fastapi import HTTPException
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    tenant_id, record_id = uuid.uuid4(), uuid.uuid4()
    monkeypatch.setenv("PARTS_INTEGRATION_TENANT_ID", str(uuid.uuid4()))
    with Session(engine) as db:
        db.add(Tenant(id=tenant_id, slug="parts-order-tenant-guard", name="Order Tenant Guard"))
        db.add(IntegrationSnapshotRecord(
            id=record_id, tenant_id=tenant_id, source_system="parts", entity_type="order",
            external_id="order-502", payload={"customer_external_id": "cust-missing",
            "total": "100", "status": "PAID", "created_at": "2026-12-20T00:00:00Z"},
            status="staged",
        ))
        db.commit()
        try:
            apply_parts_order_record(record_id, {"sub": "platform-admin"}, db)
            assert False, "tenant mismatch must be rejected"
        except HTTPException as error:
            assert error.status_code == 409
        monkeypatch.setenv("PARTS_INTEGRATION_TENANT_ID", str(tenant_id))
        monkeypatch.setenv("PARTS_ORDER_AMOUNT_MULTIPLIER", "10")
        try:
            apply_parts_order_record(record_id, {"sub": "platform-admin"}, db)
            assert False, "unmapped customer must be rejected"
        except HTTPException as error:
            assert error.status_code == 409
        assert db.query(IntegrationMapping).filter_by(tenant_id=tenant_id).count() == 0


def test_apply_parts_order_rejects_unconfirmed_order_and_invalid_amount(monkeypatch):
    from fastapi import HTTPException
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    tenant_id, record_id = uuid.uuid4(), uuid.uuid4()
    monkeypatch.setenv("PARTS_INTEGRATION_TENANT_ID", str(tenant_id))
    with Session(engine) as db:
        db.add(Tenant(id=tenant_id, slug="parts-order-status-guard", name="Order Status Guard"))
        db.add(IntegrationMapping(
            tenant_id=tenant_id, source_system="parts", entity_type="customer",
            external_id="cust-503", internal_id="partner-503", status="active",
        ))
        record = IntegrationSnapshotRecord(
            id=record_id, tenant_id=tenant_id, source_system="parts", entity_type="order",
            external_id="order-503", payload={"customer_external_id": "cust-503",
            "total": "0", "status": "CANCELLED", "created_at": "2026-12-20T00:00:00Z"},
            status="staged",
        )
        db.add(record)
        db.commit()
        try:
            apply_parts_order_record(record_id, {"sub": "platform-admin"}, db)
            assert False, "cancelled orders must not be invoiced"
        except HTTPException as error:
            assert error.status_code == 409
        record.payload = {**record.payload, "status": "PAID"}
        db.commit()
        try:
            apply_parts_order_record(record_id, {"sub": "platform-admin"}, db)
            assert False, "zero amount must not be invoiced"
        except HTTPException as error:
            assert error.status_code == 422
