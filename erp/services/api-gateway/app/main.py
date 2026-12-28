import os
import uuid
from contextlib import asynccontextmanager
from typing import Any

import httpx
import jwt
from fastapi import FastAPI, Header, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from jwt import PyJWKClient

ISSUER = os.environ["OIDC_ISSUER"].rstrip("/")
AUDIENCE = os.getenv("OIDC_AUDIENCE", "erp-api")
ALLOWED_CLIENTS = {x.strip() for x in os.getenv("OIDC_ALLOWED_CLIENTS", "erp-web").split(",") if x.strip()}
JWKS = PyJWKClient(f"{ISSUER}/protocol/openid-connect/certs", cache_jwk_set=True, lifespan=300)
UPSTREAMS = {
    "core": os.getenv("CORE_API_URL", "http://core-api:8000"),
    "inventory": os.getenv("INVENTORY_API_URL", "http://inventory-api:8000"),
    "hr": os.getenv("HR_API_URL", "http://hr-api:8000"),
}
TIMEOUT = httpx.Timeout(20.0, connect=3.0)


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.http = httpx.AsyncClient(timeout=TIMEOUT, follow_redirects=False)
    yield
    await app.state.http.aclose()


app = FastAPI(title="Statour ERP API Gateway", version="0.1.0", lifespan=lifespan, docs_url=None, redoc_url=None)
app.add_middleware(CORSMiddleware, allow_origins=[os.getenv("ERP_WEB_ORIGIN", "https://erp.partstator.ir")], allow_credentials=False, allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"], allow_headers=["Authorization", "Content-Type", "Idempotency-Key"])


@app.get("/health")
async def health():
    return {"status": "ok", "service": "erp-api-gateway"}


@app.get("/api/v1/meta")
async def meta():
    return {"service": "erp-api-gateway", "api_version": "v1", "modules": {**{k: "available" for k in UPSTREAMS}, "finance": "blocked_pending_tenant_isolation"}}


def verify_access_token(authorization: str | None, requested_tenant: str | None) -> tuple[dict[str, Any], str]:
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
    realm_roles = claims.get("realm_access", {}).get("roles", [])
    if "erp-user" not in realm_roles:
        raise HTTPException(403, "ERP user role is required")
    memberships = claims.get("tenant_ids", [])
    if isinstance(memberships, str):
        memberships = [memberships]
    try:
        allowed_tenants = {str(uuid.UUID(str(value))) for value in memberships}
        tenant_id = str(uuid.UUID(str(requested_tenant)))
    except (ValueError, TypeError, AttributeError):
        raise HTTPException(403, "A valid active tenant and tenant membership claim are required")
    if not allowed_tenants or tenant_id not in allowed_tenants:
        raise HTTPException(403, "User is not a member of the requested tenant")
    return claims, tenant_id


@app.api_route("/api/v1/{module}/{path:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"])
@app.api_route("/api/v1/{module}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"])
async def proxy_module(request: Request, module: str, path: str = "", authorization: str | None = Header(default=None), x_tenant_id: str | None = Header(default=None, alias="X-Tenant-ID")):
    if module == "finance":
        raise HTTPException(503, "Finance API is withheld until tenant-scoped authorization and data isolation are completed")
    if module not in UPSTREAMS:
        raise HTTPException(404, "ERP module not found")
    claims, tenant_id = verify_access_token(authorization, x_tenant_id)
    if module == "finance":
        upstream_path = f"/api/v1/finance/{path}" if path else "/api/v1/finance"
    else:
        upstream_path = f"/api/v1/{path}" if path else "/api/v1"
    if module == "core" and path == "meta":
        upstream_path = "/api/v1/meta"
    target = UPSTREAMS[module].rstrip("/") + upstream_path
    body = await request.body()
    headers = {
        "Authorization": authorization or "",
        "X-Tenant-ID": tenant_id,
        "X-ERP-Subject": str(claims["sub"]),
        "X-ERP-Client": str(claims.get("azp", "")),
        "Content-Type": request.headers.get("content-type", "application/json"),
    }
    if request.headers.get("idempotency-key"):
        headers["Idempotency-Key"] = request.headers["idempotency-key"]
    try:
        response = await request.app.state.http.request(
            request.method, target, params=request.query_params, content=body, headers=headers
        )
    except httpx.TimeoutException:
        raise HTTPException(504, "ERP module timed out")
    except httpx.HTTPError:
        raise HTTPException(502, "ERP module is unavailable")
    excluded = {"content-encoding", "transfer-encoding", "connection", "content-length"}
    response_headers = {k: v for k, v in response.headers.items() if k.lower() not in excluded}
    return Response(content=response.content, status_code=response.status_code,
                    headers=response_headers, media_type=response.headers.get("content-type"))
