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
