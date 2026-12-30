import asyncio
import os
os.environ.setdefault("OIDC_ISSUER", "https://identity.test.invalid/realms/statour")
os.environ.setdefault("ERP_INTERNAL_SERVICE_TOKEN", "ci-internal-token")

import httpx
import app.main as gateway


def test_accepted_parts_payment_event_creates_core_workflow_task(monkeypatch):
    async def run():
        forwarded = []
        gateway.CORE_URL = "http://core.test"
        gateway.UPSTREAMS["finance"] = "http://finance.test"

        async def upstream(request: httpx.Request):
            forwarded.append(request)
            if request.url.host == "finance.test":
                assert request.url.path == "/internal/v1/integrations/parts/events"
                assert request.headers["X-Statour-Timestamp"] == "1767000000"
                return httpx.Response(200, json={"accepted": True, "event_id": "parts-payment-ci-1"})
            assert request.url.host == "core.test"
            assert request.url.path == "/internal/v1/integrations/parts/events"
            assert request.headers["X-ERP-Service-Token"] == gateway.INTERNAL_TOKEN
            body = __import__("json").loads(request.content)
            assert body["event_id"] == "parts-payment-ci-1"
            assert body["event_type"] == "commerce.payment.confirmed"
            assert body["tenant_id"] == "4f7b76b0-5ef5-45a6-8b5b-1e9d8b7d9a10"
            assert body["order_id"] == "order-ci-1"
            return httpx.Response(201, json={"id": "workflow-ci-1", "status": "open"})

        gateway.app.state.http = httpx.AsyncClient(transport=httpx.MockTransport(upstream))
        try:
            transport = httpx.ASGITransport(app=gateway.app)
            async with httpx.AsyncClient(transport=transport, base_url="http://gateway.test") as client:
                event = {
                    "event_id": "parts-payment-ci-1",
                    "event_type": "commerce.payment.confirmed",
                    "tenant_id": "4f7b76b0-5ef5-45a6-8b5b-1e9d8b7d9a10",
                    "data": {"order_id": "order-ci-1", "amount_minor": 125000, "currency": "IRR"},
                }
                response = await client.post(
                    "/internal/v1/finance/parts/events",
                    json=event,
                    headers={"X-Statour-Timestamp": "1767000000", "X-Statour-Signature": "test-signature"},
                )
                assert response.status_code == 200, response.text
                assert len(forwarded) == 2
        finally:
            await gateway.app.state.http.aclose()

    asyncio.run(run())


def test_core_workflow_failure_is_retryable_after_finance_acceptance(monkeypatch):
    async def run():
        gateway.CORE_URL = "http://core.test"
        gateway.UPSTREAMS["finance"] = "http://finance.test"

        async def upstream(request: httpx.Request):
            if request.url.host == "finance.test":
                return httpx.Response(200, json={"accepted": True})
            return httpx.Response(503, json={"detail": "core unavailable"})

        gateway.app.state.http = httpx.AsyncClient(transport=httpx.MockTransport(upstream))
        try:
            transport = httpx.ASGITransport(app=gateway.app)
            async with httpx.AsyncClient(transport=transport, base_url="http://gateway.test") as client:
                response = await client.post(
                    "/internal/v1/finance/parts/events",
                    json={
                        "event_id": "parts-payment-ci-2",
                        "event_type": "commerce.payment.confirmed",
                        "tenant_id": "4f7b76b0-5ef5-45a6-8b5b-1e9d8b7d9a10",
                        "data": {"order_id": "order-ci-2"},
                    },
                    headers={"X-Statour-Timestamp": "1767000000", "X-Statour-Signature": "test-signature"},
                )
                assert response.status_code == 502
        finally:
            await gateway.app.state.http.aclose()

    asyncio.run(run())


def test_workflow_module_proxies_to_core_for_inventory_role(monkeypatch):
    async def run():
        tenant_id = "4f7b76b0-5ef5-45a6-8b5b-1e9d8b7d9a10"
        gateway.CORE_URL = "http://core.test"
        gateway.UPSTREAMS["workflow"] = gateway.CORE_URL
        monkeypatch.setattr(gateway, "verify_access_token", lambda authorization: {"sub": "inventory-user", "realm_access": {"roles": ["erp-user"]}, "azp": "erp-web"})
        seen = []

        async def upstream(request: httpx.Request):
            seen.append(request)
            if request.url.path.startswith("/internal/v1/tenants/"):
                return httpx.Response(200, json={"allowed": True, "role": "inventory"})
            assert request.url.host == "core.test"
            assert request.url.path == "/api/v1/workflow/tasks"
            assert request.headers["X-Tenant-Role"] == "inventory"
            return httpx.Response(201, json={"id": "task-1", "status": "open"})

        gateway.app.state.http = httpx.AsyncClient(transport=httpx.MockTransport(upstream))
        try:
            transport = httpx.ASGITransport(app=gateway.app)
            async with httpx.AsyncClient(transport=transport, base_url="http://gateway.test") as client:
                response = await client.post(
                    "/api/v1/workflow/tasks",
                    headers={"Authorization": "Bearer ci-token", "X-Tenant-ID": tenant_id},
                    json={"title": "Check paid order", "description": "", "priority": "high"},
                )
                assert response.status_code == 201, response.text
                assert len(seen) == 2
        finally:
            await gateway.app.state.http.aclose()

    asyncio.run(run())
