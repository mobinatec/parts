import os
import tempfile

DB_FILE = tempfile.NamedTemporaryFile(prefix="erp-inventory-test-", suffix=".db", delete=False).name
os.environ["DATABASE_URL"] = f"sqlite:///{DB_FILE}"

from fastapi.testclient import TestClient
from app.main import app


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


def test_parts_internal_reservation_bridge_is_idempotent_and_supports_transitions(monkeypatch):
    import uuid
    suffix = uuid.uuid4().hex[:8]
    tenant = "4f7b76b0-5ef5-45a6-8b5b-1e9d8b7d9a10"
    service_token = "ci-inventory-internal-token"
    monkeypatch.setenv("ERP_INTERNAL_SERVICE_TOKEN", service_token)
    monkeypatch.setenv("PARTS_STOCK_PROJECTION_ENABLED", "true")
    monkeypatch.setenv("PARTS_INTEGRATION_TENANT_ID", tenant)
    headers = {"X-Tenant-ID": tenant, "X-ERP-Service-Token": service_token}
    with TestClient(app) as client:
        warehouse = client.post("/api/v1/warehouses", headers=headers,
            json={"code": "PARTS-" + suffix, "name": "Parts bridge"})
        item = client.post("/api/v1/items", headers=headers,
            json={"sku": "PARTS-SKU-" + suffix, "name": "Parts bridge item"})
        assert warehouse.status_code == 201 and item.status_code == 201
        warehouse_code = warehouse.json()["code"]
        item_id = item.json()["id"]
        receipt = client.post("/api/v1/movements",
            headers={**headers, "Idempotency-Key": "parts-receipt-" + suffix},
            json={"item_id": item_id, "quantity": "8", "movement_type": "receipt",
                  "warehouse_id": warehouse.json()["id"]})
        assert receipt.status_code == 201, receipt.text

        event_id = "parts-reserve-" + suffix
        payload = {
            "tenant_id": tenant, "event_id": event_id, "order_id": "order-" + suffix,
            "order_line_id": "line-" + suffix, "sku": item.json()["sku"],
            "quantity": "3", "warehouse_code": warehouse_code,
        }
        reserved = client.post("/internal/v1/integrations/parts/reservations",
            headers=headers, json=payload)
        assert reserved.status_code == 201, reserved.text
        replay = client.post("/internal/v1/integrations/parts/reservations",
            headers=headers, json=payload)
        assert replay.status_code == 201 and replay.json()["replayed"] is True

        transition_payload = {
            "tenant_id": tenant, "order_id": payload["order_id"],
            "order_line_id": payload["order_line_id"],
        }
        fulfilled = client.post(f"/internal/v1/integrations/parts/reservations/{event_id}/fulfill",
            headers=headers, json=transition_payload)
        assert fulfilled.status_code == 200, fulfilled.text
        replay_fulfilled = client.post(f"/internal/v1/integrations/parts/reservations/{event_id}/fulfill",
            headers=headers, json=transition_payload)
        assert replay_fulfilled.status_code == 200 and replay_fulfilled.json()["replayed"] is True
        stock = client.get("/api/v1/stock", headers=headers)
        assert any(row["item_id"] == item_id and row["quantity"] == "5.000000" for row in stock.json())

        second_event = "parts-reserve-release-" + suffix
        second_payload = {**payload, "event_id": second_event, "order_id": "cancel-" + suffix}
        second = client.post("/internal/v1/integrations/parts/reservations",
            headers=headers, json=second_payload)
        assert second.status_code == 201, second.text
        released = client.post(f"/internal/v1/integrations/parts/reservations/{second_event}/release",
            headers=headers, json={**transition_payload, "order_id": second_payload["order_id"]})
        assert released.status_code == 200 and released.json()["status"] == "released"
        replay_released = client.post(f"/internal/v1/integrations/parts/reservations/{second_event}/release",
            headers=headers, json={**transition_payload, "order_id": second_payload["order_id"]})
        assert replay_released.status_code == 200 and replay_released.json()["replayed"] is True

        from sqlalchemy import select
        from app.main import SessionLocal
        from app.models import StockProjectionOutbox
        with SessionLocal() as db:
            projections = db.scalars(select(StockProjectionOutbox).where(
                StockProjectionOutbox.tenant_id == uuid.UUID(tenant),
                StockProjectionOutbox.sku == item.json()["sku"],
            ).order_by(StockProjectionOutbox.source_version)).all()
            assert [row.source_version for row in projections] == [1, 2, 3, 4, 5]
            assert projections[-1].payload["available_quantity"] == 5


def test_stock_projection_delivery_uses_parts_hmac_contract(monkeypatch):
    import asyncio
    import hashlib
    import hmac
    import json
    import time
    import httpx
    from app import main as inventory_main

    secret = "parts-projection-test-secret"
    payload = {
        "event_id": "erp-stock-test-1",
        "sku": "SKU-PROJECTION-1",
        "available_quantity": 7,
        "source_version": 1,
    }
    received = []
    finished = []

    async def handler(request):
        received.append(request)
        timestamp = request.headers["X-Statour-Timestamp"]
        raw = request.content
        expected = hmac.new(secret.encode(), timestamp.encode("ascii") + b"." + raw, hashlib.sha256).hexdigest()
        assert hmac.compare_digest(request.headers["X-Statour-Signature"], expected)
        assert json.loads(raw)["event_id"] == payload["event_id"]
        return httpx.Response(200, json={"ok": True})

    monkeypatch.setattr(
        inventory_main,
        "_finish_stock_projection",
        lambda event_pk, success, error="": finished.append((event_pk, success, error)),
    )

    async def deliver():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            await inventory_main._deliver_stock_projection(
                client,
                (42, payload["event_id"], payload),
                "https://parts.example/api/v1/integrations/erp/stock-projection",
                secret,
            )

    asyncio.run(deliver())
    assert len(received) == 1
    assert finished == [(42, True, "")]


def test_stale_stock_projection_version_is_acknowledged_but_other_conflicts_retry(monkeypatch):
    import asyncio
    import httpx
    from app import main as inventory_main

    finished = []
    monkeypatch.setattr(
        inventory_main,
        "_finish_stock_projection",
        lambda event_pk, success, error="": finished.append((event_pk, success, error)),
    )
    payload = {
        "event_id": "erp-stock-test-stale",
        "sku": "SKU-PROJECTION-STALE",
        "available_quantity": 4,
        "source_version": 2,
    }

    async def stale_handler(request):
        return httpx.Response(409, text="Stale stock projection version")

    async def conflict_handler(request):
        return httpx.Response(409, text="Event ID was already used with a different payload")

    async def deliver(handler, event_pk):
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            await inventory_main._deliver_stock_projection(
                client,
                (event_pk, payload["event_id"] + str(event_pk), payload),
                "https://parts.example/api/v1/integrations/erp/stock-projection",
                "parts-projection-test-secret",
            )

    asyncio.run(deliver(stale_handler, 43))
    assert finished == [(43, True, "")]

    finished.clear()
    asyncio.run(deliver(conflict_handler, 44))
    assert len(finished) == 1 and finished[0][0:2] == (44, False)
    assert "HTTPStatusError" in finished[0][2]


def test_parts_product_import_requires_service_token_and_is_idempotent(monkeypatch):
    import uuid
    tenant = str(uuid.uuid4())
    token = "parts-product-import-test-token"
    monkeypatch.setenv("ERP_INTERNAL_SERVICE_TOKEN", token)
    payload = {"tenant_id": tenant, "external_id": "parts-product-42",
        "sku": "PARTS-OEM-42", "name": "Brake pad", "unit": "piece", "is_active": True}
    headers = {"X-Tenant-ID": tenant, "X-ERP-Service-Token": token}
    with TestClient(app) as client:
        denied = client.post("/internal/v1/integrations/parts/products",
            headers={"X-Tenant-ID": tenant, "X-ERP-Service-Token": "wrong"}, json=payload)
        assert denied.status_code == 401
        first = client.post("/internal/v1/integrations/parts/products", headers=headers, json=payload)
        assert first.status_code == 201 and first.json()["created"] is True
        replay = client.post("/internal/v1/integrations/parts/products", headers=headers, json=payload)
        assert replay.status_code == 201 and replay.json()["created"] is False
        assert replay.json()["item_id"] == first.json()["item_id"]
        update = client.post("/internal/v1/integrations/parts/products", headers=headers,
            json={**payload, "name": "Brake pad updated", "update_existing": True,
                  "expected_item_id": first.json()["item_id"]})
        assert update.status_code == 201 and update.json()["created"] is False
        mismatch = client.post("/internal/v1/integrations/parts/products", headers=headers,
            json={**payload, "name": "Should not apply", "update_existing": True,
                  "expected_item_id": str(uuid.uuid4())})
        assert mismatch.status_code == 409
        items = client.get("/api/v1/items", headers={"X-Tenant-ID": tenant})
        assert any(row["sku"] == "PARTS-OEM-42" and row["name"] == "Brake pad updated"
                   for row in items.json())
        bad_unit = client.post("/internal/v1/integrations/parts/products", headers=headers,
            json={**payload, "sku": "PARTS-OEM-43", "unit": "box"})
        assert bad_unit.status_code == 422
        existing = client.post("/api/v1/items", headers={"X-Tenant-ID": tenant},
            json={"sku": "PARTS-OEM-44", "name": "Existing item", "unit": "pcs"})
        assert existing.status_code == 201
        unit_conflict = client.post("/internal/v1/integrations/parts/products", headers=headers,
            json={**payload, "sku": "PARTS-OEM-44", "unit": "piece"})
        assert unit_conflict.status_code == 409
