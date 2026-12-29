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
from fastapi.middleware.cors import CORSMiddleware
from jwt import PyJWKClient

ISSUER = os.environ["OIDC_ISSUER"].rstrip("/")
AUDIENCE = os.getenv("OIDC_AUDIENCE", "erp-api")
ALLOWED_CLIENTS = {x.strip() for x in os.getenv("OIDC_ALLOWED_CLIENTS", "erp-web").split(",") if x.strip()}
JWKS = PyJWKClient(os.getenv("OIDC_JWKS_URL", f"{ISSUER}/protocol/openid-connect/certs"), cache_jwk_set=True, lifespan=300)
CORE_URL = os.getenv("CORE_API_URL", "http://core-api:8000").rstrip("/")
INTERNAL_TOKEN = os.environ["ERP_INTERNAL_SERVICE_TOKEN"]
PARTS_INTEGRATION_SECRET = os.getenv("STATOUR_FINANCE_INTEGRATION_SECRET", "").strip()
PARTS_SNAPSHOT_URL = os.getenv("PARTS_INTEGRATION_SNAPSHOT_URL", "").strip()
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


@app.get("/api/v1/server-time")
async def server_time():
    import time
    return {"unix_time": int(time.time())}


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


@app.post("/api/v1/platform/integrations/parts/sync/products")
async def sync_parts_products(request: Request, authorization: str | None = Header(default=None)):
    """Platform-admin initiated, paginated Parts product import; legacy stock is deliberately ignored."""
    claims = verify_access_token(authorization)
    if "platform-admin" not in claims.get("realm_access", {}).get("roles", []):
        raise HTTPException(403, "Platform administrator role is required")
    if not PARTS_INTEGRATION_SECRET:
        raise HTTPException(503, "Parts integration secret is not configured")
    if not PARTS_SNAPSHOT_URL:
        raise HTTPException(503, "Parts snapshot endpoint is not configured")

    try:
        body = await request.json()
        tenant_id = str(uuid.UUID(str(body.get("tenant_id"))))
        after_id = int(body.get("after_id", 0))
        limit = int(body.get("limit", 100))
        if after_id < 0 or limit < 1 or limit > 250:
            raise ValueError("Invalid cursor or page size")
    except (ValueError, TypeError, AttributeError):
        raise HTTPException(422, "tenant_id, non-negative after_id and limit 1..250 are required")

    started_cursor = after_id
    mapping_headers = bearer_headers(authorization or "", claims)
    try:
        tenant_response = await request.app.state.http.get(
            CORE_URL + "/api/v1/platform/tenants", headers=mapping_headers
        )
    except httpx.HTTPError:
        raise HTTPException(502, "ERP tenant registry is unavailable")
    if not 200 <= tenant_response.status_code < 300:
        raise HTTPException(502, "ERP could not validate the target tenant")
    try:
        tenants = tenant_response.json()
        tenant = next((row for row in tenants if row.get("id") == tenant_id), None)
    except (ValueError, TypeError):
        raise HTTPException(502, "ERP tenant registry returned an invalid response")
    if not tenant or tenant.get("status") != "active":
        raise HTTPException(404, "Active ERP tenant not found")

    async def record_failed_snapshot(error: str):
        try:
            await request.app.state.http.post(
                CORE_URL + "/internal/v1/integrations/parts/sync-runs",
                json={
                    "tenant_id": tenant_id, "resource": "products",
                    "cursor_before": started_cursor, "cursor_after": started_cursor,
                    "fetched_count": 0, "applied_count": 0, "failed_count": 0,
                    "status": "failed", "error_summary": error[:1000],
                },
                headers={"X-ERP-Service-Token": INTERNAL_TOKEN},
            )
        except httpx.HTTPError:
            pass

    snapshot_payload = {"resource": "products", "after_id": after_id, "limit": limit, "require_sku": True}
    raw = json.dumps(snapshot_payload, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode("utf-8")
    timestamp = str(int(time.time()))
    signature = hmac.new(
        PARTS_INTEGRATION_SECRET.encode("utf-8"),
        timestamp.encode("ascii") + b"." + raw,
        hashlib.sha256,
    ).hexdigest()
    signed_headers = {
        "Content-Type": "application/json",
        "X-Statour-Timestamp": timestamp,
        "X-Statour-Signature": signature,
    }
    try:
        source_response = await request.app.state.http.post(PARTS_SNAPSHOT_URL, content=raw, headers=signed_headers)
    except httpx.TimeoutException:
        await record_failed_snapshot("Parts product snapshot timed out")
        raise HTTPException(504, "Parts product snapshot timed out")
    except httpx.HTTPError:
        await record_failed_snapshot("Parts product snapshot is unavailable")
        raise HTTPException(502, "Parts product snapshot is unavailable")
    if not 200 <= source_response.status_code < 300:
        await record_failed_snapshot(f"Parts product snapshot returned HTTP {source_response.status_code}")
        raise HTTPException(502, f"Parts product snapshot returned HTTP {source_response.status_code}")
    try:
        snapshot = source_response.json()
        items = snapshot["items"]
        if not isinstance(items, list):
            raise ValueError("items must be an array")
        next_after_id = int(snapshot.get("next_after_id", after_id))
        if next_after_id < after_id:
            raise ValueError("snapshot cursor moved backwards")
        if items:
            last_external_id = int(items[-1]["external_id"])
            if last_external_id <= after_id or last_external_id != next_after_id:
                raise ValueError("snapshot cursor does not match the last exported record")
        elif next_after_id != after_id:
            raise ValueError("empty snapshot page cannot advance the cursor")
    except (ValueError, TypeError, KeyError):
        await record_failed_snapshot("Parts product snapshot response has an invalid schema")
        raise HTTPException(502, "Parts product snapshot response has an invalid schema")

    fetched_count = len(items)
    applied_count = 0
    failed = []
    internal_headers = {
        "Content-Type": "application/json",
        "X-Tenant-ID": tenant_id,
        "X-ERP-Service-Token": INTERNAL_TOKEN,
    }
    mapping_headers = dict(mapping_headers)
    mapping_headers["Content-Type"] = "application/json"

    for item in items:
        if not isinstance(item, dict):
            failed.append("source record: item is not an object")
            continue
        external_id = str(item.get("external_id") or "").strip()
        sku = str(item.get("sku") or "").strip()
        name = str(item.get("name") or "").strip()
        if not external_id or not sku or not name:
            failed.append(f"source record {external_id or 'unknown'}: missing external_id, SKU or name")
            continue
        upsert_payload = {
            "external_id": external_id,
            "sku": sku,
            "name": name,
            "unit": str(item.get("unit") or "piece"),
            "is_active": bool(item.get("is_active", True)),
        }
        try:
            item_response = await request.app.state.http.post(
                UPSTREAMS["inventory"].rstrip("/") + "/internal/v1/integrations/parts/products/upsert",
                json=upsert_payload,
                headers=internal_headers,
            )
            if not 200 <= item_response.status_code < 300:
                failed.append(f"SKU {sku}: ERP inventory HTTP {item_response.status_code}")
                continue
            internal_item = item_response.json()
            mapping_response = await request.app.state.http.post(
                CORE_URL + "/api/v1/platform/integrations/parts/mappings",
                json={
                    "tenant_id": tenant_id,
                    "entity_type": "product",
                    "external_id": external_id,
                    "internal_id": str(internal_item["id"]),
                    "metadata": {"sku": sku},
                },
                headers=mapping_headers,
            )
            if not 200 <= mapping_response.status_code < 300:
                failed.append(f"SKU {sku}: ERP mapping HTTP {mapping_response.status_code}")
                continue
            applied_count += 1
        except httpx.TimeoutException:
            failed.append(f"SKU {sku}: upstream timeout")
        except httpx.HTTPError:
            failed.append(f"SKU {sku}: upstream service unavailable")
        except (ValueError, KeyError, TypeError):
            failed.append(f"SKU {sku}: invalid upstream response")

    failed_count = len(failed)
    sync_status = "succeeded" if failed_count == 0 else "partial"
    error_summary = "; ".join(failed[:10])[:1000]
    run_payload = {
        "tenant_id": tenant_id,
        "resource": "products",
        "cursor_before": started_cursor,
        "cursor_after": next_after_id,
        "fetched_count": fetched_count,
        "applied_count": applied_count,
        "failed_count": failed_count,
        "status": sync_status,
        "error_summary": error_summary,
    }
    try:
        run_response = await request.app.state.http.post(
            CORE_URL + "/internal/v1/integrations/parts/sync-runs",
            json=run_payload,
            headers={"X-ERP-Service-Token": INTERNAL_TOKEN},
        )
        if not 200 <= run_response.status_code < 300:
            raise HTTPException(502, "ERP could not persist the Parts sync checkpoint")
        run_data = run_response.json()
    except httpx.TimeoutException:
        raise HTTPException(504, "ERP sync checkpoint persistence timed out; safely retry the same cursor")
    except httpx.HTTPError:
        raise HTTPException(502, "ERP sync checkpoint service is unavailable")
    return {
        "resource": "products",
        "tenant_id": tenant_id,
        "status": sync_status,
        "fetched_count": fetched_count,
        "applied_count": applied_count,
        "failed_count": failed_count,
        "errors": failed[:20],
        "cursor": run_data.get("cursor", started_cursor),
        "next_after_id": next_after_id,
        "has_more": bool(snapshot.get("has_more", False)),
        "run_id": run_data.get("id"),
        "legacy_site_quantity_imported": False,
        "sku_only": True,
    }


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
    return Response(content=response.content, status_code=response.status_code, media_type=response.headers.get("content-type"))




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
