import asyncio
import hashlib
import hmac
import json
import time

import httpx

import app.main as gateway


def test_platform_admin_product_sync_is_signed_mapped_and_does_not_import_legacy_stock(monkeypatch):
    async def run():
        secret = "parts-snapshot-secret-for-ci"
        internal_token = "erp-internal-service-token-for-ci"
        tenant_id = "4f7b76b0-5ef5-45a6-8b5b-1e9d8b7d9a10"
        monkeypatch.setattr(gateway, "PARTS_INTEGRATION_SECRET", secret)
        monkeypatch.setattr(gateway, "PARTS_SNAPSHOT_URL", "https://parts.test/api/v1/integrations/erp/snapshot")
        monkeypatch.setattr(gateway, "INTERNAL_TOKEN", internal_token)
        monkeypatch.setattr(gateway, "CORE_URL", "http://core.test")
        monkeypatch.setitem(gateway.UPSTREAMS, "inventory", "http://inventory.test")
        monkeypatch.setattr(gateway, "verify_access_token", lambda _: {
            "sub": "platform-admin-subject",
            "realm_access": {"roles": ["platform-admin"]},
        })
        monkeypatch.setattr(gateway, "bearer_headers", lambda authorization, claims: {
            "Authorization": authorization,
        })

        seen = {"tenant_lookup": 0, "source": 0, "inventory": 0, "mapping": 0, "checkpoint": 0}

        async def upstream(request: httpx.Request):
            if request.url.host == "parts.test":
                seen["source"] += 1
                raw = await request.aread()
                timestamp = request.headers["X-Statour-Timestamp"]
                expected = hmac.new(
                    secret.encode(), timestamp.encode("ascii") + b"." + raw, hashlib.sha256
                ).hexdigest()
                assert hmac.compare_digest(expected, request.headers["X-Statour-Signature"])
                assert json.loads(raw) == {"after_id": 0, "limit": 2, "require_sku": True, "resource": "products"}
                return httpx.Response(200, json={
                    "resource": "products",
                    "items": [
                        {
                            "external_id": "101",
                            "sku": "OEM-001",
                            "name": "Product One",
                            "unit": "piece",
                            "is_active": True,
                            "legacy_site_quantity": 999,
                        },
                        {
                            "external_id": "102",
                            "sku": "OEM-002",
                            "name": "Product Two",
                            "unit": "piece",
                            "is_active": True,
                            "legacy_site_quantity": 500,
                        },
                    ],
                    "count": 2,
                    "next_after_id": 102,
                    "has_more": True,
                })
            if request.url.host == "inventory.test":
                seen["inventory"] += 1
                payload = json.loads(await request.aread())
                assert "legacy_site_quantity" not in payload
                assert request.headers["X-Tenant-ID"] == tenant_id
                assert request.headers["X-ERP-Service-Token"] == internal_token
                if payload["sku"] == "OEM-002":
                    return httpx.Response(409, json={"detail": "unit mismatch"})
                assert payload == {
                    "external_id": "101",
                    "sku": "OEM-001",
                    "name": "Product One",
                    "unit": "piece",
                    "is_active": True,
                }
                return httpx.Response(200, json={
                    "id": "erp-item-1", "sku": "OEM-001", "created": True,
                })
            if request.url.host == "core.test" and request.url.path.endswith("/platform/tenants"):
                seen["tenant_lookup"] += 1
                assert request.headers["Authorization"] == "Bearer platform-admin-token"
                return httpx.Response(200, json=[{
                    "id": tenant_id, "slug": "tenant", "name": "Tenant", "status": "active",
                }])
            if request.url.host == "core.test" and request.url.path.endswith("/mappings"):
                seen["mapping"] += 1
                payload = json.loads(await request.aread())
                assert payload["tenant_id"] == tenant_id
                assert payload["external_id"] == "101"
                assert payload["internal_id"] == "erp-item-1"
                assert payload["entity_type"] == "product"
                assert request.headers["Authorization"] == "Bearer platform-admin-token"
                return httpx.Response(201, json={"id": "mapping-1"})
            if request.url.host == "core.test" and request.url.path.endswith("/sync-runs"):
                seen["checkpoint"] += 1
                payload = json.loads(await request.aread())
                assert payload["status"] == "partial"
                assert payload["fetched_count"] == 2
                assert payload["applied_count"] == 1
                assert payload["failed_count"] == 1
                assert payload["cursor_before"] == 0
                assert payload["cursor_after"] == 102
                return httpx.Response(201, json={"id": "sync-run-1", "cursor": 0})
            raise AssertionError(f"Unexpected upstream request: {request.method} {request.url}")

        gateway.app.state.http = httpx.AsyncClient(transport=httpx.MockTransport(upstream))
        try:
            transport = httpx.ASGITransport(app=gateway.app)
            async with httpx.AsyncClient(transport=transport, base_url="http://gateway.test") as client:
                response = await client.post(
                    "/api/v1/platform/integrations/parts/sync/products",
                    headers={"Authorization": "Bearer platform-admin-token"},
                    json={"tenant_id": tenant_id, "after_id": 0, "limit": 2},
                )
                assert response.status_code == 200, response.text
                result = response.json()
                assert result["status"] == "partial"
                assert result["fetched_count"] == 2
                assert result["applied_count"] == 1
                assert result["failed_count"] == 1
                assert result["cursor"] == 0
                assert result["next_after_id"] == 102
                assert result["has_more"] is True
                assert result["legacy_site_quantity_imported"] is False
                assert result["sku_only"] is True
                assert seen == {"tenant_lookup": 1, "source": 1, "inventory": 2, "mapping": 1, "checkpoint": 1}
                monkeypatch.setattr(gateway, "verify_access_token", lambda _: {
                    "sub": "ordinary-user", "realm_access": {"roles": ["member"]},
                })
                denied = await client.post(
                    "/api/v1/platform/integrations/parts/sync/products",
                    headers={"Authorization": "Bearer ordinary-user-token"},
                    json={"tenant_id": tenant_id, "after_id": 0, "limit": 10},
                )
                assert denied.status_code == 403
                assert seen == {"tenant_lookup": 1, "source": 1, "inventory": 1, "mapping": 1, "checkpoint": 1}
        finally:
            await gateway.app.state.http.aclose()

    asyncio.run(run())
