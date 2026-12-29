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


def test_parts_product_mapping_reserves_paid_order_stock_idempotently(monkeypatch):
    import uuid
    tenant = str(uuid.uuid4())
    monkeypatch.setenv("ERP_INTERNAL_SERVICE_TOKEN", "inventory-test-secret")
    monkeypatch.setenv("ERP_FINANCE_TENANT_ID", tenant)
    with TestClient(app) as client:
        headers = {"X-Tenant-ID": tenant}
        warehouse = client.post("/api/v1/warehouses", headers=headers,
            json={"code": "PARTS-MAIN", "name": "Parts fulfilment"})
        item = client.post("/api/v1/items", headers=headers,
            json={"sku": "PART-ERP-001", "name": "Mapped part"})
        assert warehouse.status_code == 201 and item.status_code == 201
        warehouse_id, item_id = warehouse.json()["id"], item.json()["id"]
        receipt = client.post("/api/v1/movements",
            headers={**headers, "Idempotency-Key": "parts-stock-receipt-01"},
            json={"item_id": item_id, "quantity": "8", "movement_type": "receipt", "warehouse_id": warehouse_id})
        assert receipt.status_code == 201, receipt.text
        mapping = client.post("/api/v1/parts-product-mappings", headers=headers, json={
            "parts_part_id": "parts-catalog-778", "item_id": item_id, "warehouse_id": warehouse_id})
        assert mapping.status_code == 201, mapping.text

        event = {"event_id": "parts-payment-test-778", "order_id": "order-778",
                 "items": [{"order_item_id": "order-line-778", "part_id": "parts-catalog-778", "quantity": 3}]}
        internal_headers = {"X-ERP-Service-Token": "inventory-test-secret"}
        reserved = client.post("/internal/v1/integrations/parts/payment-confirmed",
            headers=internal_headers, json=event)
        assert reserved.status_code == 200, reserved.text
        assert reserved.json()["status"] == "reserved"
        assert len(reserved.json()["reserved"]) == 1
        replay = client.post("/internal/v1/integrations/parts/payment-confirmed",
            headers=internal_headers, json=event)
        assert replay.status_code == 200, replay.text
        assert replay.json()["reserved"][0]["replayed"] is True

        shortage = client.post("/internal/v1/integrations/parts/payment-confirmed",
            headers=internal_headers, json={"event_id": "parts-payment-test-779", "order_id": "order-779",
                "items": [{"order_item_id": "order-line-779", "part_id": "parts-catalog-778", "quantity": 6}]})
        assert shortage.status_code == 409
        reservations = client.get("/api/v1/reservations", headers=headers)
        assert reservations.status_code == 200
        assert len([row for row in reservations.json() if row["status"] == "reserved"]) == 1


def test_reservation_fulfillment_posts_stock_issue_once():
    import uuid
    tenant = str(uuid.uuid4())
    headers = {"X-Tenant-ID": tenant}
    with TestClient(app) as client:
        warehouse = client.post("/api/v1/warehouses", headers=headers,
            json={"code": "FULFILL", "name": "Fulfilment"})
        item = client.post("/api/v1/items", headers=headers,
            json={"sku": "FULFILL-SKU", "name": "Fulfilment item"})
        assert warehouse.status_code == 201 and item.status_code == 201
        warehouse_id, item_id = warehouse.json()["id"], item.json()["id"]
        received = client.post("/api/v1/movements",
            headers={**headers, "Idempotency-Key": "fulfill-receipt-01"},
            json={"item_id": item_id, "quantity": "9", "movement_type": "receipt",
                  "warehouse_id": warehouse_id})
        assert received.status_code == 201, received.text
        reservation = client.post("/api/v1/reservations",
            headers={**headers, "Idempotency-Key": "fulfill-reserve-01"},
            json={"item_id": item_id, "warehouse_id": warehouse_id, "quantity": "4"})
        assert reservation.status_code == 201, reservation.text
        reservation_id = reservation.json()["id"]

        fulfilled = client.post(f"/api/v1/reservations/{reservation_id}/fulfill", headers=headers)
        assert fulfilled.status_code == 200, fulfilled.text
        assert fulfilled.json()["status"] == "fulfilled"
        assert fulfilled.json()["balance"] == "5.000000"
        replay = client.post(f"/api/v1/reservations/{reservation_id}/fulfill", headers=headers)
        assert replay.status_code == 200 and replay.json()["replayed"] is True
        stock = client.get("/api/v1/stock", headers=headers)
        assert stock.status_code == 200 and stock.json()[0]["quantity"] == "5.000000"
        movements = client.get("/api/v1/movements", headers=headers)
        issues = [row for row in movements.json() if row["type"] == "issue"]
        assert len(issues) == 1 and issues[0]["quantity"] == "4.000000"
        released = client.post(f"/api/v1/reservations/{reservation_id}/release", headers=headers)
        assert released.status_code == 409
