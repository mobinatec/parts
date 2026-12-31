import os
import logging
import uuid
import hashlib
import hmac
import json
import time
from contextlib import asynccontextmanager
from typing import Any
from urllib.parse import quote

import httpx
import jwt
from fastapi import FastAPI, Header, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from jwt import PyJWKClient

ISSUER = os.environ["OIDC_ISSUER"].rstrip("/")
AUDIENCE = os.getenv("OIDC_AUDIENCE", "erp-api")
ALLOWED_CLIENTS = {x.strip() for x in os.getenv("OIDC_ALLOWED_CLIENTS", "erp-web").split(",") if x.strip()}
JWKS = PyJWKClient(os.getenv("OIDC_JWKS_URL", f"{ISSUER}/protocol/openid-connect/certs"), cache_jwk_set=True, lifespan=300)
CORE_URL = os.getenv("CORE_API_URL", "http://core-api:8000").rstrip("/")
INTERNAL_TOKEN = os.environ["ERP_INTERNAL_SERVICE_TOKEN"]
PARTS_INTEGRATION_SECRET = os.getenv("STATOUR_FINANCE_INTEGRATION_SECRET", "").strip()
UPSTREAMS = {
    "core": CORE_URL,
    "workflow": CORE_URL,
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


@app.get("/api/v1/server-time")
async def server_time():
    import time
    return JSONResponse({"unix_time": time.time()}, headers={"Cache-Control": "no-store, no-cache, must-revalidate", "Pragma": "no-cache"})


@app.get("/health")
async def health():
    return {"status": "ok", "service": "erp-api-gateway"}

@app.get("/internal/health/finance")
async def finance_health(request: Request):
    try:
        response = await request.app.state.http.get(UPSTREAMS["finance"].rstrip("/") + "/health")
    except httpx.HTTPError:
        raise HTTPException(503, "Finance service is unavailable")
    return Response(content=response.content, status_code=response.status_code, media_type=response.headers.get("content-type"))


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
    except Exception as exc:
        try:
            diagnostic = jwt.decode(
                token,
                options={
                    "verify_signature": False,
                    "verify_exp": False,
                    "verify_aud": False,
                    "verify_iss": False,
                },
            )
            logging.getLogger("erp.auth").warning(
                "JWT diagnostic: keys=%s has_sub=%s issuer=%s audience=%s client=%s has_exp=%s has_iat=%s",
                sorted(diagnostic.keys()),
                bool(diagnostic.get("sub")),
                diagnostic.get("iss"),
                diagnostic.get("aud"),
                diagnostic.get("azp"),
                bool(diagnostic.get("exp")),
                bool(diagnostic.get("iat")),
            )
        except Exception as diagnostic_error:
            logging.getLogger("erp.auth").warning(
                "JWT diagnostic decode failed: %s", type(diagnostic_error).__name__
            )
        logging.getLogger("erp.auth").warning(
            "Access token validation failed: %s: %s",
            type(exc).__name__, str(exc)[:300]
        )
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
    return Response(content=response.content, status_code=response.status_code, media_type=response.headers.get("content-type"))


@app.get("/api/v1/me/parts/orders")
async def my_parts_orders(request: Request, authorization: str | None = Header(default=None)):
    claims = verify_access_token(authorization)
    try:
        response = await request.app.state.http.get(
            CORE_URL + "/api/v1/me/parts/orders",
            params=request.query_params,
            headers=bearer_headers(authorization or "", claims),
        )
    except httpx.TimeoutException:
        raise HTTPException(504, "Core order summary request timed out")
    except httpx.HTTPError:
        raise HTTPException(503, "Core order summary service is unavailable")
    return Response(content=response.content, status_code=response.status_code,
                    media_type=response.headers.get("content-type"))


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
    # Finance validates the HMAC and commits its durable inbox before Core
    # receives an idempotent operational task for the same commerce event.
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
        return Response(content=response.content, status_code=response.status_code,
                        media_type=response.headers.get("content-type"))
    try:
        event = json.loads(body)
    except (TypeError, ValueError):
        raise HTTPException(422, "Accepted finance event is not valid JSON")
    data = event.get("data") if isinstance(event, dict) else None
    data = data if isinstance(data, dict) else {}
    event_type = str(event.get("event_type", "")) if isinstance(event, dict) else ""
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
    return Response(content=response.content, status_code=response.status_code,
                    media_type=response.headers.get("content-type"))


@app.post("/internal/v1/inventory/parts/reservations")
async def parts_inventory_reservation(request: Request):
    """Authenticated Parts-to-ERP command bridge; not exposed through browser bearer auth."""
    raw = await request.body()
    if len(raw) > 256_000:
        raise HTTPException(413, "Inventory integration payload too large")
    timestamp = request.headers.get("X-Statour-Timestamp", "")
    signature = request.headers.get("X-Statour-Signature", "")
    if not PARTS_INTEGRATION_SECRET:
        raise HTTPException(503, "Parts integration secret is not configured")
    try:
        sent_at = int(timestamp)
    except (TypeError, ValueError):
        raise HTTPException(401, "Invalid integration timestamp")
    if abs(int(time.time()) - sent_at) > 300:
        raise HTTPException(401, "Integration request expired")
    expected = hmac.new(PARTS_INTEGRATION_SECRET.encode(), timestamp.encode("ascii") + b"." + raw, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, signature):
        raise HTTPException(401, "Invalid integration signature")
    try:
        payload = json.loads(raw or b"{}")
        tenant_id = str(uuid.UUID(str(payload["tenant_id"])))
        event_id = str(payload["event_id"])
    except (ValueError, TypeError, KeyError):
        raise HTTPException(422, "tenant_id and event_id are required")
    target = UPSTREAMS["inventory"].rstrip("/") + "/internal/v1/integrations/parts/reservations"
    try:
        response = await request.app.state.http.post(target, content=raw, headers={
            "Content-Type": "application/json",
            "X-Tenant-ID": tenant_id,
            "X-ERP-Service-Token": INTERNAL_TOKEN,
            "Idempotency-Key": event_id,
        })
    except httpx.TimeoutException:
        raise HTTPException(504, "Inventory reservation timed out")
    except httpx.HTTPError:
        raise HTTPException(502, "Inventory integration is unavailable")
    return Response(content=response.content, status_code=response.status_code, media_type=response.headers.get("content-type"))




@app.post("/internal/v1/inventory/parts/reservations/{event_id}/{action}")
async def parts_inventory_reservation_transition(event_id: str, action: str, request: Request):
    if action not in {"release", "fulfill"}:
        raise HTTPException(404, "Unsupported reservation transition")
    raw = await request.body()
    if len(raw) > 64_000:
        raise HTTPException(413, "Inventory integration payload too large")
    timestamp = request.headers.get("X-Statour-Timestamp", "")
    signature = request.headers.get("X-Statour-Signature", "")
    if not PARTS_INTEGRATION_SECRET:
        raise HTTPException(503, "Parts integration secret is not configured")
    try:
        sent_at = int(timestamp)
    except (TypeError, ValueError):
        raise HTTPException(401, "Invalid integration timestamp")
    if abs(int(time.time()) - sent_at) > 300:
        raise HTTPException(401, "Integration request expired")
    expected = hmac.new(PARTS_INTEGRATION_SECRET.encode(), timestamp.encode("ascii") + b"." + raw, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, signature):
        raise HTTPException(401, "Invalid integration signature")
    try:
        payload = json.loads(raw or b"{}")
        tenant_id = str(uuid.UUID(str(payload["tenant_id"])))
    except (ValueError, TypeError, KeyError):
        raise HTTPException(422, "tenant_id is required")
    target = UPSTREAMS["inventory"].rstrip("/") + f"/internal/v1/integrations/parts/reservations/{quote(event_id, safe='')}/{action}"
    try:
        response = await request.app.state.http.post(target, content=raw, headers={
            "Content-Type": "application/json", "X-Tenant-ID": tenant_id,
            "X-ERP-Service-Token": INTERNAL_TOKEN,
        })
    except httpx.TimeoutException:
        raise HTTPException(504, "Inventory reservation transition timed out")
    except httpx.HTTPError:
        raise HTTPException(502, "Inventory integration is unavailable")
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
        "workflow": {"owner", "admin", "inventory", "finance", "hr", "member"},
        "inventory": {"owner", "admin", "inventory"},
        "hr": {"owner", "admin", "hr"},
        "finance": {"owner", "admin", "finance"},
    }
    if request.method not in {"GET", "HEAD"} and membership_role not in write_roles.get(module, {"owner", "admin"}):
        raise HTTPException(403, f"Tenant role '{membership_role}' cannot modify the {module} module")

    if module == "workflow":
        upstream_path = f"/api/v1/workflow/{path}" if path else "/api/v1/workflow"
    else:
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
