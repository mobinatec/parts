import json
import os
import uuid
from contextlib import asynccontextmanager
from typing import Any
from urllib.parse import quote

import httpx
import jwt
from fastapi import FastAPI, Header, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from jwt import PyJWKClient

ISSUER = os.environ["OIDC_ISSUER"].rstrip("/")
AUDIENCE = os.getenv("OIDC_AUDIENCE", "erp-api")
ALLOWED_CLIENTS = {x.strip() for x in os.getenv("OIDC_ALLOWED_CLIENTS", "erp-web").split(",") if x.strip()}
JWKS = PyJWKClient(os.getenv("OIDC_JWKS_URL", f"{ISSUER}/protocol/openid-connect/certs"), cache_jwk_set=True, lifespan=300)
CORE_URL = os.getenv("CORE_API_URL", "http://core-api:8000").rstrip("/")
INTERNAL_TOKEN = os.environ["ERP_INTERNAL_SERVICE_TOKEN"]
UPSTREAMS = {
    "core": CORE_URL,
    "inventory": os.getenv("INVENTORY_API_URL", "http://inventory-api:8000"),
    "hr": os.getenv("HR_API_URL", "http://hr-api:8000"),
    "finance": os.getenv("FINANCE_API_URL", "http://finance-api:8000"),
}
TIMEOUT = httpx.Timeout(20.0, connect=3.0)


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.http = httpx.AsyncClient(timeout=TIMEOUT, follow_redirects=False)
    yield
    await app.state.http.aclose()


app = FastAPI(title="Statour ERP API Gateway", version="0.2.0", lifespan=lifespan, docs_url=None, redoc_url=None)
app.add_middleware(CORSMiddleware, allow_origins=[os.getenv("ERP_WEB_ORIGIN", "https://erp.partstator.ir")], allow_credentials=False, allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"], allow_headers=["Authorization", "Content-Type", "Idempotency-Key", "X-Tenant-ID"])


@app.get("/health")
async def health():
    return {"status": "ok", "service": "erp-api-gateway"}


@app.get("/api/v1/meta")
async def meta():
    return {"service": "erp-api-gateway", "api_version": "v1", "modules": {**{k: "available" for k in UPSTREAMS}, "finance": "available"}}


def verify_access_token(authorization: str | None) -> dict[str, Any]:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(401, "Bearer access token is required", headers={"WWW-Authenticate": "Bearer"})
    token = authorization[7:].strip()
    if not token:
        raise HTTPException(401, "Empty bearer token")
    try:
        signing_key = JWKS.get_signing_key_from_jwt(token).key
        claims = jwt.decode(token, signing_key, algorithms=["RS256"], issuer=ISSUER, audience=AUDIENCE,
                            options={"require": ["exp", "iat", "iss", "sub", "aud"]}, leeway=30)
    except Exception:
        raise HTTPException(401, "Access token is invalid or expired", headers={"WWW-Authenticate": "Bearer"})
    if claims.get("azp") not in ALLOWED_CLIENTS:
        raise HTTPException(403, "Token client is not permitted")
    roles = claims.get("realm_access", {}).get("roles", [])
    if "erp-user" not in roles and "platform-admin" not in roles:
        raise HTTPException(403, "ERP user role is required")
    return claims


def bearer_headers(authorization: str, claims: dict) -> dict[str, str]:
    return {"Authorization": authorization, "X-ERP-Subject": str(claims["sub"]), "X-ERP-Client": str(claims.get("azp", ""))}


@app.get("/api/v1/me/tenants")
async def my_tenants(request: Request, authorization: str | None = Header(default=None)):
    claims = verify_access_token(authorization)
    try:
        response = await request.app.state.http.get(CORE_URL + "/api/v1/me/tenants", headers=bearer_headers(authorization or "", claims))
    except httpx.HTTPError:
        raise HTTPException(503, "Core tenant registry is unavailable")
    if response.status_code < 200 or response.status_code >= 300:
        return Response(content=response.content, status_code=response.status_code, media_type=response.headers.get("content-type"))
    return Response(content=response.content, status_code=response.status_code, media_type=response.headers.get("content-type"))


@app.api_route("/api/v1/platform/{path:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"])
@app.api_route("/api/v1/platform", methods=["GET", "POST", "PUT", "PATCH", "DELETE"])
async def platform_proxy(request: Request, path: str = "", authorization: str | None = Header(default=None)):
    claims = verify_access_token(authorization)
    if "platform-admin" not in claims.get("realm_access", {}).get("roles", []):
        raise HTTPException(403, "Platform administrator role is required")
    target = CORE_URL + ("/api/v1/platform/" + path if path else "/api/v1/platform")
    headers = bearer_headers(authorization or "", claims)
    headers["Content-Type"] = request.headers.get("content-type", "application/json")
    try:
        response = await request.app.state.http.request(request.method, target, params=request.query_params, content=await request.body(), headers=headers)
    except httpx.TimeoutException:
        raise HTTPException(504, "Core tenant registry timed out")
    except httpx.HTTPError:
        raise HTTPException(503, "Core tenant registry is unavailable")
    return Response(content=response.content, status_code=response.status_code, media_type=response.headers.get("content-type"))


@app.post("/internal/v1/finance/parts/events")
async def parts_finance_event_ingress(request: Request):
    # The finance service verifies the HMAC over the exact raw body. This route
    # only forwards the signed request across the private service network.
    body = await request.body()
    if len(body) > 1_000_000:
        raise HTTPException(413, "Event payload too large")
    timestamp = request.headers.get("X-Statour-Timestamp", "")
    signature = request.headers.get("X-Statour-Signature", "")
    if not timestamp or not signature:
        raise HTTPException(401, "Signed integration headers are required")
    target = UPSTREAMS["finance"].rstrip("/") + "/internal/v1/integrations/parts/events"
    try:
        response = await request.app.state.http.post(target, content=body, headers={
            "Content-Type": request.headers.get("content-type", "application/json"),
            "X-Statour-Timestamp": timestamp,
            "X-Statour-Signature": signature,
        })
    except httpx.TimeoutException:
        raise HTTPException(504, "Finance integration timed out")
    except httpx.HTTPError:
        raise HTTPException(502, "Finance integration is unavailable")
    if response.is_error:
        return Response(content=response.content, status_code=response.status_code, media_type=response.headers.get("content-type"))

    # Finance is the durable inbox for the signed commerce event. Once it has
    # accepted the event, create the matching tenant-scoped operational task.
    # Both consumers are idempotent, so Parts outbox retries safely if Core is
    # temporarily unavailable after Finance has committed.
    try:
        event = json.loads(body)
    except (TypeError, ValueError):
        raise HTTPException(422, "Accepted finance event is not valid JSON")
    data = event.get("data") if isinstance(event, dict) else None
    data = data if isinstance(data, dict) else {}
    event_type = str(event.get("event_type", "")) if isinstance(event, dict) else ""
    if event_type == "commerce.payment.confirmed" and isinstance(data.get("items"), list):
        inventory_event = {
            "event_id": event.get("event_id"),
            "order_id": str(data.get("order_id", event.get("order_id", ""))),
            "items": [
                {
                    "order_item_id": str(line.get("order_item_id", "")),
                    "part_id": str(line.get("part_id", "")),
                    "quantity": line.get("quantity"),
                }
                for line in data["items"] if isinstance(line, dict)
            ],
        }
        if inventory_event["items"] and all(line["order_item_id"] and line["part_id"] and isinstance(line["quantity"], int) and line["quantity"] > 0 for line in inventory_event["items"]):
            try:
                inventory_response = await request.app.state.http.post(
                    UPSTREAMS["inventory"].rstrip("/") + "/internal/v1/integrations/parts/payment-confirmed",
                    json=inventory_event,
                    headers={"X-ERP-Service-Token": INTERNAL_TOKEN},
                )
            except httpx.TimeoutException:
                raise HTTPException(504, "Inventory reservation integration timed out; Parts should retry the event")
            except httpx.HTTPError:
                raise HTTPException(502, "Inventory reservation integration is unavailable")
            # Stock shortage or missing catalog mapping is a business exception:
            # keep the payment durable and let the Core workflow assign an exception task.
            if inventory_response.status_code >= 500 or inventory_response.status_code in {401, 403, 422}:
                raise HTTPException(502, "Inventory integration did not accept the paid order")
    if event_type in {"commerce.payment.confirmed", "commerce.order.fulfilled", "commerce.payment.refunded"}:
        workflow_event = {
            "event_id": event.get("event_id"),
            "event_type": event_type,
            "tenant_id": event.get("tenant_id"),
            "order_id": data.get("order_id", event.get("order_id")),
            "amount_minor": data.get("amount_minor", event.get("amount_minor")),
            "currency": data.get("currency", event.get("currency", "IRR")),
        }
        if not all(workflow_event.get(key) is not None for key in ("event_id", "tenant_id", "order_id")):
            raise HTTPException(422, "Commerce event is missing event_id, tenant_id or data.order_id")
        try:
            core_response = await request.app.state.http.post(
                CORE_URL + "/internal/v1/integrations/parts/events",
                json=workflow_event,
                headers={"X-ERP-Service-Token": INTERNAL_TOKEN},
            )
        except httpx.TimeoutException:
            raise HTTPException(504, "Core workflow integration timed out; Parts should retry the event")
        except httpx.HTTPError:
            raise HTTPException(502, "Core workflow integration is unavailable; Parts should retry the event")
        if core_response.is_error:
            raise HTTPException(502, "Core did not accept the commerce workflow event")
    return Response(content=response.content, status_code=response.status_code, media_type=response.headers.get("content-type"))


@app.api_route("/api/v1/{module}/{path:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"])
@app.api_route("/api/v1/{module}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"])
async def proxy_module(request: Request, module: str, path: str = "", authorization: str | None = Header(default=None), x_tenant_id: str | None = Header(default=None, alias="X-Tenant-ID")):
    if module not in UPSTREAMS:
        raise HTTPException(404, "ERP module not found")
    claims = verify_access_token(authorization)
    try:
        tenant_id = str(uuid.UUID(str(x_tenant_id)))
    except (ValueError, TypeError, AttributeError):
        raise HTTPException(400, "A valid X-Tenant-ID is required")
    membership_url = CORE_URL + f"/internal/v1/tenants/{tenant_id}/members/{quote(str(claims['sub']), safe='')}"
    try:
        membership = await request.app.state.http.get(membership_url, headers={"X-ERP-Service-Token": INTERNAL_TOKEN})
    except httpx.HTTPError:
        raise HTTPException(503, "Tenant membership service is unavailable")
    if membership.status_code != 200:
        raise HTTPException(503, "Tenant membership could not be verified")
    membership_data = membership.json()
    if not membership_data.get("allowed"):
        raise HTTPException(403, "User is not an active member of the requested tenant")
    membership_role = membership_data.get("role", "viewer")
    write_roles = {
        "core": {"owner", "admin"},
        "inventory": {"owner", "admin", "inventory"},
        "hr": {"owner", "admin", "hr"},
        "finance": {"owner", "admin", "finance"},
    }
    if request.method not in {"GET", "HEAD"} and membership_role not in write_roles.get(module, {"owner", "admin"}):
        raise HTTPException(403, f"Tenant role '{membership_role}' cannot modify the {module} module")

    upstream_path = f"/api/v1/{path}" if path else "/api/v1"
    if module == "core" and path == "meta":
        upstream_path = "/api/v1/meta"
    target = UPSTREAMS[module].rstrip("/") + upstream_path
    headers = bearer_headers(authorization or "", claims)
    headers.update({"X-Tenant-ID": tenant_id, "X-Tenant-Role": membership_role, "Content-Type": request.headers.get("content-type", "application/json")})
    if module == "finance":
        headers["X-ERP-Service-Token"] = INTERNAL_TOKEN
    if request.headers.get("idempotency-key"):
        headers["Idempotency-Key"] = request.headers["idempotency-key"]
    try:
        response = await request.app.state.http.request(request.method, target, params=request.query_params, content=await request.body(), headers=headers)
    except httpx.TimeoutException:
        raise HTTPException(504, "ERP module timed out")
    except httpx.HTTPError:
        raise HTTPException(502, "ERP module is unavailable")
    excluded = {"content-encoding", "transfer-encoding", "connection", "content-length"}
    response_headers = {k: v for k, v in response.headers.items() if k.lower() not in excluded}
    return Response(content=response.content, status_code=response.status_code, headers=response_headers, media_type=response.headers.get("content-type"))
