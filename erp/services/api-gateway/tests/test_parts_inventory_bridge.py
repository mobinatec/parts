import asyncio
import hashlib
import hmac
import json
import time

import httpx

import app.main as gateway


def test_parts_inventory_bridge_verifies_hmac_and_forwards_tenant_and_service_token(monkeypatch):
    async def run():
        secret = "ci-parts-integration-secret"
        internal_token = "ci-erp-internal-service-token"
        monkeypatch.setattr(gateway, "PARTS_INTEGRATION_SECRET", secret)
        monkeypatch.setattr(gateway, "INTERNAL_TOKEN", internal_token)
        forwarded = []

        async def upstream(request: httpx.Request):
            forwarded.append(request)
            assert request.url.path == "/internal/v1/integrations/parts/reservations"
            assert request.headers["X-Tenant-ID"] == "4f7b76b0-5ef5-45a6-8b5b-1e9d8b7d9a10"
            assert request.headers["X-ERP-Service-Token"] == internal_token
            return httpx.Response(201, json={"reservation_id": "reservation-ci", "status": "reserved"})

        gateway.app.state.http = httpx.AsyncClient(transport=httpx.MockTransport(upstream))
        try:
            transport = httpx.ASGITransport(app=gateway.app)
            async with httpx.AsyncClient(transport=transport, base_url="http://gateway.test") as client:
                payload = {
                    "tenant_id": "4f7b76b0-5ef5-45a6-8b5b-1e9d8b7d9a10",
                    "event_id": "parts-event-ci-0001",
                    "order_id": "order-ci-1",
                    "order_line_id": "line-ci-1",
                    "sku": "SKU-CI-1",
                    "quantity": "2",
                    "warehouse_code": "MAIN",
                }
                raw = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode()
                timestamp = str(int(time.time()))
                signature = hmac.new(secret.encode(), timestamp.encode("ascii") + b"." + raw, hashlib.sha256).hexdigest()
                headers = {
                    "Content-Type": "application/json",
                    "X-Statour-Timestamp": timestamp,
                    "X-Statour-Signature": signature,
                }
                response = await client.post("/internal/v1/inventory/parts/reservations", content=raw, headers=headers)
                assert response.status_code == 201, response.text
                assert response.json()["status"] == "reserved"
                assert len(forwarded) == 1

                invalid = await client.post(
                    "/internal/v1/inventory/parts/reservations",
                    content=raw,
                    headers={**headers, "X-Statour-Signature": "0" * 64},
                )
                assert invalid.status_code == 401
                assert len(forwarded) == 1
        finally:
            await gateway.app.state.http.aclose()

    asyncio.run(run())
