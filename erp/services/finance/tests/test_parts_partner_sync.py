import hashlib
import hmac
import json
import uuid

import httpx
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.models import Base, BusinessPartner, PartnerContract
from app.parts_partner_sync import _signed_snapshot, upsert_business_partner, upsert_marketplace_contract


def test_upsert_customer_and_seller_contract_without_sensitive_payout_fields():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    tenant_id = uuid.uuid4()
    with Session(engine) as db:
        customer = {
            "external_id": "customer-100",
            "name": "Customer One",
            "phone": "+989121234567",
            "email": "customer@example.invalid",
            "company_name": "Customer Co",
            "city": "Tehran",
            "address": "Example address",
            "postal_code": "1234567890",
            "is_active": True,
        }
        first = upsert_business_partner(db, tenant_id, "customer", customer)
        first_id = first.id
        second = upsert_business_partner(db, tenant_id, "customer", {**customer, "name": "Customer Updated"})
        assert second.id == first_id and second.name == "Customer Updated"

        store = {
            "external_id": "store-200",
            "name": "Store Two",
            "status": "ACTIVE",
            "commission_rate": "10.00",
            "payout_iban": "IR000000000000000000000000",
            "payout_name": "Not stored",
        }
        partner = upsert_business_partner(db, tenant_id, "marketplace_store", store,
            {"slug": "store-two", "status": "ACTIVE"})
        upsert_marketplace_contract(db, tenant_id, store)
        contract = db.scalar(select(PartnerContract).where(
            PartnerContract.tenant_id == tenant_id,
            PartnerContract.partner_id == "store-200",
        ))
        assert partner.active is True
        assert partner.attributes == {"slug": "store-two", "status": "ACTIVE"}
        assert contract is not None and contract.commission_bps == 1000 and contract.active is True
        assert "payout_iban" not in partner.attributes


def test_parts_partner_snapshot_request_is_hmac_signed():
    captured = {}
    payload = {"resource": "sellers", "after_id": 20, "supplier_after_id": 8, "limit": 200}

    def handler(request):
        captured["body"] = request.content
        captured["timestamp"] = request.headers["X-Statour-Timestamp"]
        captured["signature"] = request.headers["X-Statour-Signature"]
        return httpx.Response(200, json={
            "resource": "sellers", "items": [], "has_more": False, "next_after_id": 20,
            "supplier_entities": [], "supplier_has_more": False, "supplier_next_after_id": 8,
        })

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        result = _signed_snapshot(client, "https://api.partstator.ir/api/v1/integrations/erp/snapshot",
            "partner-sync-test-secret", payload)
    expected = hmac.new(b"partner-sync-test-secret",
        captured["timestamp"].encode("ascii") + b"." + captured["body"], hashlib.sha256).hexdigest()
    assert hmac.compare_digest(captured["signature"], expected)
    assert result["supplier_next_after_id"] == 8
    assert json.loads(captured["body"])["supplier_after_id"] == 8


def test_parts_partner_sync_status_and_retry_require_tenant_admin(monkeypatch):
    from fastapi.testclient import TestClient
    from app.main import app

    tenant = str(uuid.uuid4())
    monkeypatch.setenv("ERP_PARTS_PARTNER_SYNC_ENABLED", "true")
    monkeypatch.setenv("ERP_INVENTORY_TENANT_ID", tenant)
    headers = {
        "X-ERP-Service-Token": "finance-test-internal-token",
        "X-Tenant-ID": tenant,
        "X-ERP-Subject": "test-admin",
        "X-Tenant-Role": "admin",
    }
    with TestClient(app) as client:
        status = client.get("/api/v1/parts-partners-sync/status", headers=headers)
        assert status.status_code == 200
        assert status.json()["enabled"] is True
        assert status.json()["partner_counts"]["customer"] == 0
        assert status.json()["resources"]["customers"]["status"] == "NOT_STARTED"
        queued = client.post("/api/v1/parts-partners-sync/retry?resource=all", headers=headers)
        assert queued.status_code == 200
        assert set(queued.json()["queued"]) == {"customers", "sellers"}
