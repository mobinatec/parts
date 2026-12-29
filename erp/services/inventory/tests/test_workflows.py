import os
import tempfile

DB_FILE = tempfile.NamedTemporaryFile(prefix="erp-inventory-test-", suffix=".db", delete=False).name
os.environ["DATABASE_URL"] = f"sqlite:///{DB_FILE}"

from fastapi.testclient import TestClient
from sqlalchemy import select
from app.main import app, SessionLocal
from app.models import StockProjectionOutbox, Item, StockBalance, PartsCatalogSyncState
from app.parts_catalog_sync import upsert_parts_product, _signed_request


def test_transfer_reservations_and_count_adjustments():
    with TestClient(app) as client:
        tenant = "2f7b76b0-5ef5-45a6-8b5b-1e9d8b7d9a10"
        headers = {"X-Tenant-ID": tenant}
        warehouse_a = client.post("/api/v1/warehouses", headers=headers, json={"code": "A", "name": "Main"})
        warehouse_b = client.post("/api/v1/warehouses", headers=headers, json={"code": "B", "name": "Secondary"})
        assert warehouse_a.status_code == 201 and warehouse_b.status_code == 201
        a, b = warehouse_a.json()["id"], warehouse_b.json()["id"]

        item = client.post("/api/v1/items", headers=headers, json={"sku": "SKU-1", "name": "Test item", "unit": "piece"})
        assert item.status_code == 201
        item_id = item.json()["id"]

        receipt = client.post("/api/v1/movements", headers={**headers, "Idempotency-Key": "receipt-0001"}, json={
            "item_id": item_id, "quantity": "10", "movement_type": "receipt", "warehouse_id": a
        })
        assert receipt.status_code == 201, receipt.text

        reservation = client.post("/api/v1/reservations", headers={**headers, "Idempotency-Key": "reserve-0001"}, json={
            "item_id": item_id, "warehouse_id": a, "quantity": "6"
        })
        assert reservation.status_code == 201, reservation.text
        blocked = client.post("/api/v1/movements", headers={**headers, "Idempotency-Key": "issue-0001"}, json={
            "item_id": item_id, "quantity": "5", "movement_type": "issue", "warehouse_id": a
        })
        assert blocked.status_code == 409

        transfer = client.post("/api/v1/transfers", headers={**headers, "Idempotency-Key": "transfer-0001"}, json={
            "item_id": item_id, "source_warehouse_id": a, "destination_warehouse_id": b, "quantity": "5"
        })
        assert transfer.status_code == 409
        released = client.post(f"/api/v1/reservations/{reservation.json()['id']}/release", headers=headers)
        assert released.status_code == 200

        transfer = client.post("/api/v1/transfers", headers={**headers, "Idempotency-Key": "transfer-0002"}, json={
            "item_id": item_id, "source_warehouse_id": a, "destination_warehouse_id": b, "quantity": "4"
        })
        assert transfer.status_code == 201, transfer.text

        count = client.post("/api/v1/counts", headers=headers, json={
            "item_id": item_id, "warehouse_id": b, "counted_quantity": "5", "note": "physical count"
        })
        assert count.status_code == 201, count.text
        approved = client.post(f"/api/v1/counts/{count.json()['id']}/approve", headers=headers)
        assert approved.status_code == 200, approved.text
        stock = client.get("/api/v1/stock", headers=headers)
        assert stock.status_code == 200
        assert any(row["warehouse_id"] == b and row["quantity"] == "5.000000" for row in stock.json())


def test_purchase_order_partial_receipt_and_tenant_isolation():
    import uuid
    suffix = uuid.uuid4().hex[:8]
    with TestClient(app) as client:
        tenant = "9a7b76b0-5ef5-45a6-8b5b-1e9d8b7d9a10"
        other_tenant = "8a7b76b0-5ef5-45a6-8b5b-1e9d8b7d9a10"
        headers = {"X-Tenant-ID": tenant}
        warehouse = client.post("/api/v1/warehouses", headers=headers,
            json={"code": "PO-" + suffix, "name": "Purchasing warehouse"})
        assert warehouse.status_code == 201, warehouse.text
        item = client.post("/api/v1/items", headers=headers,
            json={"sku": "PO-SKU-" + suffix, "name": "Purchased item", "unit": "piece"})
        assert item.status_code == 201, item.text
        supplier = client.post("/api/v1/suppliers", headers=headers,
            json={"code": "SUP-" + suffix, "name": "Test supplier"})
        assert supplier.status_code == 201, supplier.text
        order = client.post("/api/v1/purchase-orders", headers=headers, json={
            "supplier_id": supplier.json()["id"], "reference": "PO-REF-" + suffix,
            "currency": "IRR", "lines": [{"item_id": item.json()["id"],
                "quantity": "10", "unit_cost_minor": 1250}],
        })
        assert order.status_code == 201, order.text
        order_id = order.json()["id"]
        line_id = client.get("/api/v1/purchase-orders", headers=headers).json()[0]["lines"][0]["id"]
        draft_receipt = client.post(f"/api/v1/purchase-orders/{order_id}/receipts",
            headers={**headers, "Idempotency-Key": "po-draft-" + suffix},
            json={"warehouse_id": warehouse.json()["id"], "lines": [
                {"purchase_order_line_id": line_id, "quantity": "4"}]})
        assert draft_receipt.status_code == 409
        approved = client.post(f"/api/v1/purchase-orders/{order_id}/approve", headers=headers)
        assert approved.status_code == 200 and approved.json()["status"] == "approved"

        receipt_payload = {"warehouse_id": warehouse.json()["id"], "reference": "GRN-" + suffix,
            "lines": [{"purchase_order_line_id": line_id, "quantity": "4"}]}
        receipt_headers = {**headers, "Idempotency-Key": "po-receipt-" + suffix}
        first = client.post(f"/api/v1/purchase-orders/{order_id}/receipts",
            headers=receipt_headers, json=receipt_payload)
        assert first.status_code == 201, first.text
        assert first.json()["status"] == "partially_received"
        replay = client.post(f"/api/v1/purchase-orders/{order_id}/receipts",
            headers=receipt_headers, json=receipt_payload)
        assert replay.status_code == 201 and replay.json()["duplicate"] is True
        changed_replay = client.post(f"/api/v1/purchase-orders/{order_id}/receipts",
            headers=receipt_headers, json={"warehouse_id": warehouse.json()["id"],
                "lines": [{"purchase_order_line_id": line_id, "quantity": "3"}]})
        assert changed_replay.status_code == 409

        second = client.post(f"/api/v1/purchase-orders/{order_id}/receipts",
            headers={**headers, "Idempotency-Key": "po-receipt2-" + suffix},
            json={"warehouse_id": warehouse.json()["id"],
                "lines": [{"purchase_order_line_id": line_id, "quantity": "6"}]})
        assert second.status_code == 201 and second.json()["status"] == "received"
        stock = client.get("/api/v1/stock", headers=headers)
        assert any(row["item_id"] == item.json()["id"] and row["quantity"] == "10.000000"
                   for row in stock.json())
        assert client.get("/api/v1/purchase-orders", headers={"X-Tenant-ID": other_tenant}).json() == []
        assert client.get("/api/v1/suppliers", headers={"X-Tenant-ID": other_tenant}).json() == []


def test_reservation_fulfillment_is_atomic_and_idempotent():
    import uuid
    suffix = uuid.uuid4().hex[:8]
    with TestClient(app) as client:
        headers = {"X-Tenant-ID": "4f7b76b0-5ef5-45a6-8b5b-1e9d8b7d9a10"}
        warehouse = client.post("/api/v1/warehouses", headers=headers,
            json={"code": "FUL-" + suffix, "name": "Fulfillment"})
        item = client.post("/api/v1/items", headers=headers,
            json={"sku": "FUL-SKU-" + suffix, "name": "Fulfillment item"})
        assert warehouse.status_code == 201 and item.status_code == 201
        warehouse_id, item_id = warehouse.json()["id"], item.json()["id"]
        receipt = client.post("/api/v1/movements",
            headers={**headers, "Idempotency-Key": "ful-receipt-" + suffix},
            json={"item_id": item_id, "quantity": "9", "movement_type": "receipt",
                  "warehouse_id": warehouse_id})
        assert receipt.status_code == 201, receipt.text
        reservation = client.post("/api/v1/reservations",
            headers={**headers, "Idempotency-Key": "ful-reserve-" + suffix},
            json={"item_id": item_id, "warehouse_id": warehouse_id,
                  "quantity": "4", "reference": "Parts order " + suffix})
        assert reservation.status_code == 201, reservation.text
        reservation_id = reservation.json()["id"]
        changed_reservation = client.post("/api/v1/reservations",
            headers={**headers, "Idempotency-Key": "ful-reserve-" + suffix},
            json={"item_id": item_id, "warehouse_id": warehouse_id,
                  "quantity": "3", "reference": "changed request"})
        assert changed_reservation.status_code == 409

        fulfill_headers = {**headers, "Idempotency-Key": "fulfill-" + suffix}
        first = client.post(f"/api/v1/reservations/{reservation_id}/fulfill",
            headers=fulfill_headers)
        assert first.status_code == 201, first.text
        assert first.json()["status"] == "fulfilled"
        assert first.json()["balance"] == "5.000000"
        replay = client.post(f"/api/v1/reservations/{reservation_id}/fulfill",
            headers=fulfill_headers)
        assert replay.status_code == 201 and replay.json()["replayed"] is True

        second_key = client.post(f"/api/v1/reservations/{reservation_id}/fulfill",
            headers={**headers, "Idempotency-Key": "fulfill2-" + suffix})
        assert second_key.status_code == 409
        stock = client.get("/api/v1/stock", headers=headers)
        assert any(row["item_id"] == item_id and row["quantity"] == "5.000000"
                   for row in stock.json())
        movements = client.get("/api/v1/movements", headers=headers).json()
        assert sum(1 for row in movements if row["reference"] == f"reservation:{reservation_id}") == 1


def test_parts_internal_reservation_maps_sku_and_is_idempotent(monkeypatch):
    import uuid
    suffix = uuid.uuid4().hex[:8]
    service_token = "test-internal-token"
    monkeypatch.setenv("ERP_INTERNAL_SERVICE_TOKEN", service_token)
    tenant_id = "4f7b76b0-5ef5-45a6-8b5b-1e9d8b7d9a10"
    with TestClient(app) as client:
        headers = {"X-Tenant-ID": tenant_id}
        warehouse = client.post("/api/v1/warehouses", headers=headers,
            json={"code": "PARTS-" + suffix, "name": "Parts integration"})
        item = client.post("/api/v1/items", headers=headers,
            json={"sku": "PARTS-SKU-" + suffix, "name": "Parts item"})
        assert warehouse.status_code == 201 and item.status_code == 201
        receipt = client.post("/api/v1/movements",
            headers={**headers, "Idempotency-Key": "parts-stock-" + suffix},
            json={"item_id": item.json()["id"], "quantity": "12",
                  "movement_type": "receipt", "warehouse_id": warehouse.json()["id"]})
        assert receipt.status_code == 201
        payload = {"tenant_id": tenant_id, "event_id": "parts-event-" + suffix,
            "order_id": "order-" + suffix, "order_line_id": "line-" + suffix,
            "sku": "PARTS-SKU-" + suffix, "quantity": "5",
            "warehouse_code": "PARTS-" + suffix}
        internal_headers = {"X-Tenant-ID": tenant_id, "X-ERP-Service-Token": service_token}
        first = client.post("/internal/v1/integrations/parts/reservations",
            headers=internal_headers, json=payload)
        assert first.status_code == 201, first.text
        assert first.json()["status"] == "reserved"
        replay = client.post("/internal/v1/integrations/parts/reservations",
            headers=internal_headers, json=payload)
        assert replay.status_code == 201 and replay.json()["replayed"] is True
        bad_auth = client.post("/internal/v1/integrations/parts/reservations",
            headers={"X-Tenant-ID": tenant_id, "X-ERP-Service-Token": "wrong"}, json=payload)
        assert bad_auth.status_code == 401
        stock = client.get("/api/v1/stock", headers=headers).json()
        assert any(row["item_id"] == item.json()["id"] and row["quantity"] == "12.000000" for row in stock)
        reservations = client.get("/api/v1/reservations", headers=headers).json()
        assert any(row["id"] == first.json()["reservation_id"] and row["status"] == "reserved" for row in reservations)


def test_parts_reservation_release_and_fulfillment_transitions(monkeypatch):
    import uuid
    suffix = uuid.uuid4().hex[:8]
    monkeypatch.setenv("ERP_INTERNAL_SERVICE_TOKEN", "test-transition-token")
    tenant_id = "4f7b76b0-5ef5-45a6-8b5b-1e9d8b7d9a10"
    headers = {"X-Tenant-ID": tenant_id, "X-ERP-Service-Token": "test-transition-token"}
    with TestClient(app) as client:
        warehouse = client.post("/api/v1/warehouses", headers={"X-Tenant-ID": tenant_id},
            json={"code": "TRANS-" + suffix, "name": "Transition"})
        item = client.post("/api/v1/items", headers={"X-Tenant-ID": tenant_id},
            json={"sku": "TRANS-SKU-" + suffix, "name": "Transition item"})
        assert warehouse.status_code == 201 and item.status_code == 201
        client.post("/api/v1/movements",
            headers={"X-Tenant-ID": tenant_id, "Idempotency-Key": "trans-stock-" + suffix},
            json={"item_id": item.json()["id"], "quantity": "10",
                  "movement_type": "receipt", "warehouse_id": warehouse.json()["id"]})
        payload = {"tenant_id": tenant_id, "order_id": "order-" + suffix,
            "order_line_id": "line-" + suffix, "sku": "TRANS-SKU-" + suffix,
            "quantity": "3", "warehouse_code": "TRANS-" + suffix}
        event_id = "trans-event-" + suffix
        created = client.post("/internal/v1/integrations/parts/reservations",
            headers=headers, json={**payload, "event_id": event_id})
        assert created.status_code == 201, created.text

        released = client.post(f"/internal/v1/integrations/parts/reservations/{event_id}/release",
            headers=headers, json={k: payload[k] for k in ("tenant_id", "order_id", "order_line_id")})
        assert released.status_code == 200 and released.json()["status"] == "released"
        released_again = client.post(f"/internal/v1/integrations/parts/reservations/{event_id}/release",
            headers=headers, json={k: payload[k] for k in ("tenant_id", "order_id", "order_line_id")})
        assert released_again.status_code == 200 and released_again.json()["replayed"] is True

        event_id2 = event_id + "-fulfill"
        created2 = client.post("/internal/v1/integrations/parts/reservations",
            headers=headers, json={**payload, "event_id": event_id2})
        assert created2.status_code == 201, created2.text
        transition_payload = {k: payload[k] for k in ("tenant_id", "order_id", "order_line_id")}
        fulfilled = client.post(f"/internal/v1/integrations/parts/reservations/{event_id2}/fulfill",
            headers=headers, json=transition_payload)
        assert fulfilled.status_code == 200, fulfilled.text
        assert fulfilled.json()["status"] == "fulfilled"
        fulfilled_again = client.post(f"/internal/v1/integrations/parts/reservations/{event_id2}/fulfill",
            headers=headers, json=transition_payload)
        assert fulfilled_again.status_code == 200 and fulfilled_again.json()["replayed"] is True


def test_stock_projection_outbox_tracks_available_quantity_across_reservation_lifecycle(monkeypatch):
    import uuid
    suffix = uuid.uuid4().hex[:8]
    monkeypatch.setenv("ERP_STOCK_PROJECTION_ENABLED", "true")
    tenant = "2f7b76b0-5ef5-45a6-8b5b-1e9d8b7d9a10"
    monkeypatch.setenv("ERP_INVENTORY_TENANT_ID", tenant)
    headers = {"X-Tenant-ID": tenant}
    with TestClient(app) as client:
        warehouse = client.post("/api/v1/warehouses", headers=headers,
            json={"code": "PROJ-" + suffix, "name": "Projection warehouse"})
        item = client.post("/api/v1/items", headers=headers,
            json={"sku": "PROJ-SKU-" + suffix, "name": "Projection item"})
        assert warehouse.status_code == 201 and item.status_code == 201
        warehouse_id, item_id = warehouse.json()["id"], item.json()["id"]
        receipt = client.post("/api/v1/movements",
            headers={**headers, "Idempotency-Key": "proj-receipt-" + suffix},
            json={"item_id": item_id, "quantity": "12", "movement_type": "receipt",
                  "warehouse_id": warehouse_id})
        assert receipt.status_code == 201, receipt.text

        reserve_one = client.post("/api/v1/reservations",
            headers={**headers, "Idempotency-Key": "proj-reserve-a-" + suffix},
            json={"item_id": item_id, "warehouse_id": warehouse_id,
                  "quantity": "5", "reference": "projection test"})
        assert reserve_one.status_code == 201, reserve_one.text
        release = client.post(f"/api/v1/reservations/{reserve_one.json()['id']}/release", headers=headers)
        assert release.status_code == 200, release.text

        reserve_two = client.post("/api/v1/reservations",
            headers={**headers, "Idempotency-Key": "proj-reserve-b-" + suffix},
            json={"item_id": item_id, "warehouse_id": warehouse_id,
                  "quantity": "5", "reference": "projection test"})
        assert reserve_two.status_code == 201, reserve_two.text
        fulfill = client.post(f"/api/v1/reservations/{reserve_two.json()['id']}/fulfill",
            headers={**headers, "Idempotency-Key": "proj-fulfill-" + suffix})
        assert fulfill.status_code == 201, fulfill.text

        with SessionLocal() as db:
            rows = db.scalars(select(StockProjectionOutbox).where(
                StockProjectionOutbox.tenant_id == uuid.UUID(tenant),
                StockProjectionOutbox.sku == "PROJ-SKU-" + suffix,
            ).order_by(StockProjectionOutbox.id)).all()
            assert [row.available_quantity for row in rows] == [12, 7, 12, 7, 7]
            assert [row.source_version for row in rows] == sorted(row.source_version for row in rows)
            assert all(row.event_id for row in rows)
            rows[0].status = "FAILED"
            rows[0].attempts = 4
            db.commit()

        status = client.get("/api/v1/stock-projections/status", headers=headers)
        assert status.status_code == 200 and status.json()["counts"]["FAILED"] == 1
        assert status.json()["latest_failed"]["sku"] == "PROJ-SKU-" + suffix
        retried = client.post("/api/v1/stock-projections/retry", headers=headers)
        assert retried.status_code == 200 and retried.json()["retried"] == 1
        with SessionLocal() as db:
            first_event = db.scalars(select(StockProjectionOutbox).where(
                StockProjectionOutbox.tenant_id == uuid.UUID(tenant),
                StockProjectionOutbox.sku == "PROJ-SKU-" + suffix,
            ).order_by(StockProjectionOutbox.id)).first()
            assert first_event.status == "PENDING" and first_event.attempts == 0


def test_stock_projection_worker_signs_and_sends_versioned_payload(monkeypatch):
    import asyncio
    import hashlib
    import hmac
    import json
    import httpx
    from app import stock_projection

    finished = []
    monkeypatch.setattr(stock_projection, "_finish", lambda event_pk, success, error="": finished.append((event_pk, success, error)))
    captured = {}

    async def handler(request):
        captured["body"] = request.content
        captured["timestamp"] = request.headers["X-Statour-Timestamp"]
        captured["signature"] = request.headers["X-Statour-Signature"]
        return httpx.Response(200, json={"accepted": True})

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            await stock_projection._deliver(client, (41, "erp-stock-test-41", "SKU-41", 7, 41),
                "https://api.partstator.ir/api/v1/integrations/erp/stock-projection",
                "stock-projection-test-secret")

    asyncio.run(run())
    payload = json.loads(captured["body"])
    assert payload == {"event_id": "erp-stock-test-41", "sku": "SKU-41",
                       "available_quantity": 7, "source_version": 41}
    expected = hmac.new(b"stock-projection-test-secret",
        captured["timestamp"].encode("ascii") + b"." + captured["body"], hashlib.sha256).hexdigest()
    assert hmac.compare_digest(captured["signature"], expected)
    assert finished == [(41, True, "")]


def test_parts_product_catalog_upsert_adopts_manual_sku_without_overwriting_stock():
    import uuid
    suffix = uuid.uuid4().hex[:8]
    tenant = uuid.UUID("2f7b76b0-5ef5-45a6-8b5b-1e9d8b7d9a10")
    headers = {"X-Tenant-ID": str(tenant)}
    with TestClient(app) as client:
        warehouse = client.post("/api/v1/warehouses", headers=headers,
            json={"code": "CAT-" + suffix, "name": "Catalog warehouse"})
        item = client.post("/api/v1/items", headers=headers,
            json={"sku": "CAT-SKU-" + suffix, "name": "Manual item"})
        assert warehouse.status_code == 201 and item.status_code == 201
        receipt = client.post("/api/v1/movements",
            headers={**headers, "Idempotency-Key": "cat-receipt-" + suffix},
            json={"item_id": item.json()["id"], "quantity": "17", "movement_type": "receipt",
                  "warehouse_id": warehouse.json()["id"]})
        assert receipt.status_code == 201, receipt.text

        with SessionLocal.begin() as db:
            mapped = db.scalar(select(Item).where(Item.tenant_id == tenant, Item.sku == "CAT-SKU-" + suffix))
            action = upsert_parts_product(db, tenant, {
                "external_id": "parts-product-" + suffix, "sku": mapped.sku,
                "name": "Parts catalog name", "category": "brakes", "brand": "OEM",
                "unit": "piece", "is_active": True,
            })
            assert action == "adopted"
            action = upsert_parts_product(db, tenant, {
                "external_id": "parts-product-" + suffix, "sku": mapped.sku,
                "name": "Updated catalog name", "category": "engine", "brand": "Brand",
                "unit": "piece", "is_active": False,
            })
            assert action == "updated"
            balance = db.scalar(select(StockBalance).where(
                StockBalance.tenant_id == tenant, StockBalance.item_id == mapped.id,
                StockBalance.warehouse_id == uuid.UUID(warehouse.json()["id"]),
            ))
            assert balance.quantity == 17
            assert mapped.name == "Updated catalog name" and mapped.is_active is False
            assert mapped.source_system == "parts" and mapped.source_external_id == "parts-product-" + suffix

            try:
                upsert_parts_product(db, tenant, {
                    "external_id": "different-parts-id", "sku": mapped.sku,
                    "name": "Conflicting product", "unit": "piece",
                })
            except ValueError as exc:
                assert "already mapped" in str(exc)
            else:
                raise AssertionError("Conflicting external product ID must be rejected")


def test_parts_snapshot_request_uses_shared_hmac_signature():
    import hashlib
    import hmac
    import httpx

    captured = {}
    payload = {"resource": "products", "after_id": 25, "limit": 250}

    def handler(request):
        captured["body"] = request.content
        captured["timestamp"] = request.headers["X-Statour-Timestamp"]
        captured["signature"] = request.headers["X-Statour-Signature"]
        return httpx.Response(200, json={"resource": "products", "items": [], "has_more": False, "next_after_id": 25})

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        result = _signed_request(client, "https://api.partstator.ir/api/v1/integrations/erp/snapshot",
            "catalog-sync-test-secret", payload)
    expected = hmac.new(b"catalog-sync-test-secret",
        captured["timestamp"].encode("ascii") + b"." + captured["body"], hashlib.sha256).hexdigest()
    assert hmac.compare_digest(captured["signature"], expected)
    assert result["resource"] == "products" and result["next_after_id"] == 25


def test_parts_catalog_sync_status_and_retry_are_tenant_scoped(monkeypatch):
    import uuid
    tenant = "2f7b76b0-5ef5-45a6-8b5b-1e9d8b7d9a10"
    monkeypatch.setenv("ERP_PARTS_PRODUCT_SYNC_ENABLED", "true")
    monkeypatch.setenv("ERP_INVENTORY_TENANT_ID", tenant)
    headers = {"X-Tenant-ID": tenant}
    with TestClient(app) as client:
        status = client.get("/api/v1/parts-catalog-sync/status", headers=headers)
        assert status.status_code == 200
        assert status.json()["enabled"] is True
        assert status.json()["status"] == "NOT_STARTED"
        assert status.json()["worker_ready"] is False

        queued = client.post("/api/v1/parts-catalog-sync/retry", headers=headers)
        assert queued.status_code == 200 and queued.json()["status"] == "PENDING"
        with SessionLocal() as db:
            state = db.get(PartsCatalogSyncState, (uuid.UUID(tenant), "products"))
            assert state is not None and state.status == "PENDING"
