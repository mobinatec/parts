import os
import secrets
import uuid
import json
import time
import hmac
import hashlib
from datetime import datetime, timezone, timedelta
from decimal import Decimal, InvalidOperation
from typing import Generator, Literal

import jwt
from fastapi import Depends, FastAPI, Header, HTTPException
from jwt import PyJWKClient
from pydantic import BaseModel, Field, ConfigDict
from sqlalchemy.exc import IntegrityError
import httpx
from sqlalchemy import select, desc, func
from sqlalchemy.orm import Session

from .database import SessionLocal, engine
from .models import Base, Tenant, TenantMembership, AuditEvent, IntegrationMapping, IntegrationSyncState, IntegrationSyncRun, IntegrationSnapshotRecord, WorkflowTask

ISSUER = os.environ["OIDC_ISSUER"].rstrip("/")
AUDIENCE = os.getenv("OIDC_AUDIENCE", "erp-api")
ALLOWED_CLIENTS = {x.strip() for x in os.getenv("OIDC_ALLOWED_CLIENTS", "erp-web").split(",") if x.strip()}
SERVICE_TOKEN = os.environ["ERP_INTERNAL_SERVICE_TOKEN"]
JWKS = PyJWKClient(os.getenv("OIDC_JWKS_URL", f"{ISSUER}/protocol/openid-connect/certs"), cache_jwk_set=True, lifespan=300)

app = FastAPI(title="ERP Core Registry", version="0.2.0", docs_url=None, redoc_url=None)


@app.on_event("startup")
def initialize_schema():
    # Alembic runs before the production process; create_all remains a local-dev/test convenience.
    runtime = os.getenv("ERP_ENV", os.getenv("ENVIRONMENT", "development")).lower()
    if runtime != "production":
        Base.metadata.create_all(bind=engine)


def audit_event(db: Session, actor: str, action: str, resource_type: str,
                resource_id: str, tenant_id: uuid.UUID | None = None, details: dict | None = None):
    db.add(AuditEvent(tenant_id=tenant_id, actor_subject=actor, action=action,
        resource_type=resource_type, resource_id=str(resource_id), details=details or {}))


def db_session() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def access_claims(authorization: str | None) -> dict:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(401, "Bearer access token is required")
    try:
        token = authorization[7:].strip()
        key = JWKS.get_signing_key_from_jwt(token).key
        claims = jwt.decode(token, key, algorithms=["RS256"], issuer=ISSUER, audience=AUDIENCE,
                            options={"require": ["exp", "iat", "iss", "sub", "aud"]}, leeway=30)
    except Exception:
        raise HTTPException(401, "Access token is invalid or expired")
    if claims.get("azp") not in ALLOWED_CLIENTS:
        raise HTTPException(403, "Token client is not permitted")
    roles = claims.get("realm_access", {}).get("roles", [])
    if "erp-user" not in roles and "platform-admin" not in roles:
        raise HTTPException(403, "ERP role is required")
    return claims


def current_user(authorization: str | None = Header(default=None)) -> dict:
    return access_claims(authorization)


def platform_admin(claims: dict = Depends(current_user)) -> dict:
    if "platform-admin" not in claims.get("realm_access", {}).get("roles", []):
        raise HTTPException(403, "Platform administrator role is required")
    return claims


class TenantInput(BaseModel):
    slug: str = Field(min_length=2, max_length=80, pattern=r"^[a-z0-9][a-z0-9-]+$")
    name: str = Field(min_length=2, max_length=180)


class MembershipInput(BaseModel):
    subject: str = Field(min_length=8, max_length=160)
    role: str = Field(default="member", pattern=r"^(owner|admin|finance|inventory|hr|viewer|member)$")

class IntegrationMappingInput(BaseModel):
    tenant_id: uuid.UUID
    entity_type: Literal["customer", "seller", "supplier", "product", "order", "payment", "warehouse"]
    external_id: str = Field(min_length=1, max_length=160)
    internal_id: str = Field(min_length=1, max_length=160)
    metadata: dict = Field(default_factory=dict)




@app.get("/health")
def health():
    from sqlalchemy import text
    with engine.connect() as connection:
        connection.execute(text("SELECT 1"))
    return {"status": "ok", "service": "erp-core", "database": "ok"}


@app.get("/api/v1/meta")
def metadata():
    return {"service": "erp-core", "api_version": "v1", "module": "core", "status": "tenant-registry"}


@app.get("/api/v1/me/tenants")
def my_tenants(claims: dict = Depends(current_user), db: Session = Depends(db_session)):
    rows = db.execute(
        select(Tenant, TenantMembership)
        .join(TenantMembership, TenantMembership.tenant_id == Tenant.id)
        .where(TenantMembership.subject == claims["sub"], TenantMembership.active.is_(True), Tenant.status == "active")
        .order_by(Tenant.name)
    ).all()
    return [{"id": str(tenant.id), "slug": tenant.slug, "name": tenant.name, "role": membership.role}
            for tenant, membership in rows]


@app.get("/api/v1/me/parts/orders")
def my_parts_orders(tenant_id: uuid.UUID, claims: dict = Depends(current_user),
                    db: Session = Depends(db_session)):
    membership = db.scalar(
        select(TenantMembership)
        .join(Tenant, Tenant.id == TenantMembership.tenant_id)
        .where(
            TenantMembership.tenant_id == tenant_id,
            TenantMembership.subject == claims["sub"],
            TenantMembership.active.is_(True),
            Tenant.status == "active",
        )
    )
    if not membership:
        raise HTTPException(403, "Active membership in the requested tenant is required")
    if membership.role not in {"owner", "admin", "finance", "inventory", "viewer"}:
        raise HTTPException(403, "Order reporting permission is required")
    rows = db.scalars(
        select(IntegrationSnapshotRecord)
        .where(
            IntegrationSnapshotRecord.tenant_id == tenant_id,
            IntegrationSnapshotRecord.source_system == "parts",
            IntegrationSnapshotRecord.entity_type == "order",
        )
        .order_by(IntegrationSnapshotRecord.last_seen_at.desc())
        .limit(100)
    ).all()
    return [{
        "external_id": row.external_id,
        "status": (row.payload or {}).get("status"),
        "payment_status": (row.payload or {}).get("payment_status"),
        "total": (row.payload or {}).get("total"),
        "created_at": (row.payload or {}).get("created_at"),
        "items_count": len((row.payload or {}).get("items") or []),
        "items": [{
            "sku": line.get("sku"), "name": line.get("name"),
            "quantity": line.get("quantity"), "unit_price": line.get("unit_price"),
            "seller_net": line.get("seller_net"),
            "platform_commission": line.get("platform_commission"),
        } for line in ((row.payload or {}).get("items") or []) if isinstance(line, dict)],
        "last_seen_at": row.last_seen_at.isoformat() if row.last_seen_at else None,
    } for row in rows]


@app.get("/api/v1/platform/tenants")
def list_tenants(_: dict = Depends(platform_admin), db: Session = Depends(db_session)):
    rows = db.scalars(select(Tenant).order_by(Tenant.name)).all()
    return [{"id": str(x.id), "slug": x.slug, "name": x.name, "status": x.status} for x in rows]


@app.post("/api/v1/platform/tenants", status_code=201)
def create_tenant(payload: TenantInput, claims: dict = Depends(platform_admin), db: Session = Depends(db_session)):
    row = Tenant(slug=payload.slug, name=payload.name.strip())
    db.add(row)
    try:
        db.flush()
        db.add(TenantMembership(tenant_id=row.id, subject=claims["sub"], role="owner", active=True))
        audit_event(db, claims["sub"], "tenant.created", "tenant", row.id, row.id,
                    {"slug": row.slug, "name": row.name})
        db.commit()
        db.refresh(row)
    except Exception:
        db.rollback()
        raise HTTPException(409, "Tenant slug already exists or could not be created")
    return {"id": str(row.id), "slug": row.slug, "name": row.name, "status": row.status}


@app.get("/api/v1/platform/tenants/{tenant_id}/members")
def list_tenant_members(tenant_id: uuid.UUID, _: dict = Depends(platform_admin), db: Session = Depends(db_session)):
    tenant = db.get(Tenant, tenant_id)
    if not tenant:
        raise HTTPException(404, "Tenant not found")
    rows = db.scalars(select(TenantMembership).where(
        TenantMembership.tenant_id == tenant_id
    ).order_by(TenantMembership.role, TenantMembership.subject)).all()
    return [{"id": str(row.id), "subject": row.subject, "role": row.role,
             "active": row.active, "created_at": row.created_at.isoformat() if row.created_at else None}
            for row in rows]


@app.post("/api/v1/platform/tenants/{tenant_id}/members", status_code=201)
def add_member(tenant_id: uuid.UUID, payload: MembershipInput, claims: dict = Depends(platform_admin), db: Session = Depends(db_session)):
    tenant = db.get(Tenant, tenant_id)
    if not tenant or tenant.status != "active":
        raise HTTPException(404, "Active tenant not found")
    row = db.scalar(select(TenantMembership).where(
        TenantMembership.tenant_id == tenant_id, TenantMembership.subject == payload.subject
    ))
    if row:
        row.role = payload.role
        row.active = True
    else:
        row = TenantMembership(tenant_id=tenant_id, subject=payload.subject, role=payload.role, active=True)
        db.add(row)
    # Materialize the membership UUID before recording its audit reference.
    db.flush()
    audit_event(db, claims["sub"], "membership.granted_or_updated", "membership", row.id,
                tenant_id, {"subject": row.subject, "role": row.role, "active": row.active})
    db.commit()
    return {"tenant_id": str(tenant_id), "subject": row.subject, "role": row.role, "active": row.active}


@app.delete("/api/v1/platform/tenants/{tenant_id}/members/{subject}")
def revoke_member(tenant_id: uuid.UUID, subject: str, claims: dict = Depends(platform_admin), db: Session = Depends(db_session)):
    row = db.scalar(select(TenantMembership).where(
        TenantMembership.tenant_id == tenant_id, TenantMembership.subject == subject
    ))
    if not row:
        raise HTTPException(404, "Membership not found")
    row.active = False
    audit_event(db, claims["sub"], "membership.revoked", "membership", row.id,
                tenant_id, {"subject": row.subject})
    db.commit()
    return {"revoked": True, "tenant_id": str(tenant_id), "subject": subject}


@app.get("/internal/v1/tenants/{tenant_id}/members/{subject}")
def check_membership(tenant_id: uuid.UUID, subject: str, x_erp_service_token: str | None = Header(default=None), db: Session = Depends(db_session)):
    if not x_erp_service_token or not secrets.compare_digest(x_erp_service_token, SERVICE_TOKEN):
        raise HTTPException(401, "Service authentication failed")
    row = db.scalar(select(TenantMembership).join(Tenant, Tenant.id == TenantMembership.tenant_id).where(
        TenantMembership.tenant_id == tenant_id, TenantMembership.subject == subject,
        TenantMembership.active.is_(True), Tenant.status == "active"
    ))
    return {"allowed": bool(row), "role": row.role if row else None}



@app.post("/api/v1/platform/integrations/parts/records/{record_id}/apply-partner")
def apply_parts_partner_record(record_id: uuid.UUID, claims: dict = Depends(platform_admin),
                               db: Session = Depends(db_session)):
    record = db.get(IntegrationSnapshotRecord, record_id)
    if not record or record.source_system != "parts" or record.entity_type not in {"customer", "supplier"}:
        raise HTTPException(404, "Staged Parts customer/supplier record not found")
    if record.status not in {"staged", "mapped"}:
        raise HTTPException(409, "Only staged or previously mapped partner records can be applied")
    tenant = db.get(Tenant, record.tenant_id)
    if not tenant or tenant.status != "active":
        raise HTTPException(404, "Active ERP tenant not found")
    configured_tenant = os.getenv("PARTS_INTEGRATION_TENANT_ID", "").strip()
    if not configured_tenant or configured_tenant != str(record.tenant_id):
        raise HTTPException(409, "Configured Parts integration tenant does not match the staged partner tenant")
    data = record.payload or {}
    name = str(data.get("name") or "").strip()
    if not name:
        raise HTTPException(422, "Parts customer/supplier name is required")
    mapping = db.scalar(select(IntegrationMapping).where(
        IntegrationMapping.tenant_id == record.tenant_id,
        IntegrationMapping.source_system == "parts",
        IntegrationMapping.entity_type == record.entity_type,
        IntegrationMapping.external_id == record.external_id,
    ))
    finance_url = os.getenv("FINANCE_API_URL", "").strip().rstrip("/")
    service_token = os.getenv("ERP_INTERNAL_SERVICE_TOKEN", "").strip()
    if not finance_url or not service_token:
        raise HTTPException(503, "Private Finance service connection is not configured")
    request_payload = {
        "tenant_id": str(record.tenant_id),
        "external_id": record.external_id,
        "partner_type": record.entity_type,
        "name": name,
        "company_name": data.get("company_name"),
        "phone": data.get("phone"),
        "email": data.get("email"),
        "city": data.get("city"),
        "address": data.get("address"),
        "postal_code": data.get("postal_code"),
        "active": bool(data.get("is_active", True)),
    }
    try:
        with httpx.Client(timeout=httpx.Timeout(15.0, connect=5.0), follow_redirects=False) as client:
            response = client.post(finance_url + "/internal/v1/integrations/parts/partners",
                json=request_payload, headers={
                    "X-Tenant-ID": str(record.tenant_id),
                    "X-ERP-Service-Token": service_token,
                })
            if response.status_code == 409:
                raise HTTPException(409, "Finance rejected the source record because its partner type conflicts")
            response.raise_for_status()
            result = response.json()
    except HTTPException:
        raise
    except httpx.HTTPStatusError as exc:
        raise HTTPException(502, f"ERP Finance returned HTTP {exc.response.status_code}")
    except (httpx.HTTPError, ValueError):
        raise HTTPException(502, "ERP Finance partner import failed")
    internal_id = str(result.get("partner_id") or "")
    if not internal_id:
        raise HTTPException(502, "ERP Finance did not return a partner identifier")
    if mapping and mapping.status == "active" and mapping.internal_id != internal_id:
        raise HTTPException(409, "Existing Parts partner mapping points to a different ERP partner")
    metadata = {"partner_type": record.entity_type, "name": name}
    if mapping:
        mapping.internal_id = internal_id
        mapping.metadata_json = metadata
        mapping.status = "active"
    else:
        mapping = IntegrationMapping(
            tenant_id=record.tenant_id, source_system="parts", entity_type=record.entity_type,
            external_id=record.external_id, internal_id=internal_id,
            metadata_json=metadata, status="active",
        )
        db.add(mapping)
    record.status = "mapped"
    audit_event(db, claims["sub"], "integration.partner.applied", "integration_snapshot_record",
                record.id, record.tenant_id, {"external_id": record.external_id,
                                              "partner_type": record.entity_type,
                                              "internal_id": internal_id})
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "ERP partner is already mapped to a different Parts record")
    return {"record_id": str(record.id), "external_id": record.external_id,
            "internal_id": internal_id, "partner_type": record.entity_type, "status": "mapped",
            "created": bool(result.get("created"))}



@app.get("/api/v1/platform/integrations/parts/status")
def parts_integration_status(tenant_id: uuid.UUID | None = None,
                            _: dict = Depends(platform_admin), db: Session = Depends(db_session)):
    """Expose readiness booleans only; never return integration secrets or credentials."""
    tenants = db.scalars(select(Tenant).where(Tenant.status == "active")).all()
    states_query = select(IntegrationSyncState).where(IntegrationSyncState.source_system == "parts")
    runs_query = select(IntegrationSyncRun).where(IntegrationSyncRun.source_system == "parts")
    if tenant_id:
        states_query = states_query.where(IntegrationSyncState.tenant_id == tenant_id)
        runs_query = runs_query.where(IntegrationSyncRun.tenant_id == tenant_id)
    states = db.scalars(states_query.order_by(IntegrationSyncState.resource)).all()
    runs = db.scalars(runs_query.order_by(IntegrationSyncRun.created_at.desc()).limit(20)).all()
    return {
        "source_system": "parts",
        "secret_configured": bool(os.getenv("STATOUR_FINANCE_INTEGRATION_SECRET", "").strip()),
        "tenant_configured": bool(os.getenv("PARTS_INTEGRATION_TENANT_ID", "").strip()),
        "selected_tenant_matches": bool(
            tenant_id and os.getenv("PARTS_INTEGRATION_TENANT_ID", "").strip() == str(tenant_id)
        ),
        "stock_projection_enabled": os.getenv("PARTS_STOCK_PROJECTION_ENABLED", "false").strip().lower() in {"1", "true", "yes"},
        "stock_projection_target_configured": bool(os.getenv("PARTS_STOCK_PROJECTION_URL", "").strip()),
        "snapshot_source_configured": bool(os.getenv("PARTS_SNAPSHOT_URL", "").strip()),
        "finance_partner_apply_ready": bool(
            os.getenv("FINANCE_API_URL", "").strip() and os.getenv("ERP_INTERNAL_SERVICE_TOKEN", "").strip()
        ),
        "parts_order_invoice_ready": bool(
            os.getenv("FINANCE_API_URL", "").strip()
            and os.getenv("ERP_INTERNAL_SERVICE_TOKEN", "").strip()
            and os.getenv("PARTS_ORDER_CURRENCY", "").strip()
            and os.getenv("PARTS_ORDER_AMOUNT_MULTIPLIER", "").strip()
            and os.getenv("PARTS_AR_ACCOUNT_CODE", "").strip()
            and os.getenv("PARTS_REVENUE_ACCOUNT_CODE", "").strip()
        ),
        "inventory_product_import_configured": bool(
            os.getenv("INVENTORY_API_URL", "").strip() and
            os.getenv("ERP_INTERNAL_SERVICE_TOKEN", "").strip()
        ),
        "staged_records": db.query(IntegrationSnapshotRecord).filter(
            IntegrationSnapshotRecord.source_system == "parts",
            IntegrationSnapshotRecord.status == "staged",
            *([IntegrationSnapshotRecord.tenant_id == tenant_id] if tenant_id else []),
        ).count(),
        "record_counts": [{
            "entity_type": entity_type,
            "status": status,
            "count": count,
        } for entity_type, status, count in db.query(
            IntegrationSnapshotRecord.entity_type,
            IntegrationSnapshotRecord.status,
            func.count(IntegrationSnapshotRecord.id),
        ).filter(
            IntegrationSnapshotRecord.source_system == "parts",
            *([IntegrationSnapshotRecord.tenant_id == tenant_id] if tenant_id else []),
        ).group_by(
            IntegrationSnapshotRecord.entity_type,
            IntegrationSnapshotRecord.status,
        ).order_by(
            IntegrationSnapshotRecord.entity_type,
            IntegrationSnapshotRecord.status,
        ).all()],
        "active_tenants": len(tenants),
        "sync_states": [{
            "tenant_id": str(x.tenant_id), "resource": x.resource, "cursor": x.cursor,
            "status": x.status, "last_started_at": x.last_started_at.isoformat() if x.last_started_at else None,
            "last_succeeded_at": x.last_succeeded_at.isoformat() if x.last_succeeded_at else None,
            "last_error": x.last_error,
        } for x in states],
        "recent_runs": [{
            "id": str(x.id), "tenant_id": str(x.tenant_id), "resource": x.resource,
            "status": x.status, "fetched_count": x.fetched_count, "applied_count": x.applied_count,
            "failed_count": x.failed_count, "cursor_before": x.cursor_before,
            "cursor_after": x.cursor_after, "error_summary": x.error_summary,
            "started_at": x.started_at.isoformat() if x.started_at else None,
            "finished_at": x.finished_at.isoformat() if x.finished_at else None,
        } for x in runs],
    }


@app.get("/api/v1/platform/integrations/parts/mappings")
def list_parts_mappings(tenant_id: uuid.UUID | None = None, entity_type: str | None = None,
                        _: dict = Depends(platform_admin), db: Session = Depends(db_session)):
    query = select(IntegrationMapping).where(IntegrationMapping.source_system == "parts")
    if tenant_id:
        query = query.where(IntegrationMapping.tenant_id == tenant_id)
    if entity_type:
        query = query.where(IntegrationMapping.entity_type == entity_type)
    rows = db.scalars(query.order_by(IntegrationMapping.entity_type, IntegrationMapping.external_id).limit(1000)).all()
    return [{
        "id": str(x.id), "tenant_id": str(x.tenant_id), "entity_type": x.entity_type,
        "external_id": x.external_id, "internal_id": x.internal_id,
        "status": x.status, "metadata": x.metadata_json,
        "created_at": x.created_at.isoformat(), "updated_at": x.updated_at.isoformat(),
    } for x in rows]


@app.post("/api/v1/platform/integrations/parts/mappings", status_code=201)
def upsert_parts_mapping(payload: IntegrationMappingInput, claims: dict = Depends(platform_admin),
                         db: Session = Depends(db_session)):
    tenant = db.get(Tenant, payload.tenant_id)
    if not tenant or tenant.status != "active":
        raise HTTPException(404, "Active ERP tenant not found")
    row = db.scalar(select(IntegrationMapping).where(
        IntegrationMapping.tenant_id == payload.tenant_id,
        IntegrationMapping.source_system == "parts",
        IntegrationMapping.entity_type == payload.entity_type,
        IntegrationMapping.external_id == payload.external_id,
    ))
    if row:
        row.internal_id = payload.internal_id
        row.metadata_json = payload.metadata
        row.status = "active"
    else:
        row = IntegrationMapping(
            tenant_id=payload.tenant_id, source_system="parts", entity_type=payload.entity_type,
            external_id=payload.external_id, internal_id=payload.internal_id,
            metadata_json=payload.metadata, status="active",
        )
        db.add(row)
    try:
        snapshot = db.scalar(select(IntegrationSnapshotRecord).where(
            IntegrationSnapshotRecord.tenant_id == payload.tenant_id,
            IntegrationSnapshotRecord.source_system == "parts",
            IntegrationSnapshotRecord.entity_type == payload.entity_type,
            IntegrationSnapshotRecord.external_id == payload.external_id,
        ))
        if snapshot:
            snapshot.status = "mapped"
        db.flush()
        audit_event(db, claims["sub"], "integration.mapping.upserted", "integration_mapping", row.id,
                    payload.tenant_id, {"source_system": "parts", "entity_type": row.entity_type,
                    "external_id": row.external_id, "internal_id": row.internal_id})
        db.commit()
        db.refresh(row)
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "This ERP record is already mapped to another Parts record")
    return {"id": str(row.id), "tenant_id": str(row.tenant_id), "entity_type": row.entity_type,
            "external_id": row.external_id, "internal_id": row.internal_id, "status": row.status}


@app.delete("/api/v1/platform/integrations/parts/mappings/{mapping_id}")
def deactivate_parts_mapping(mapping_id: uuid.UUID, claims: dict = Depends(platform_admin),
                             db: Session = Depends(db_session)):
    row = db.get(IntegrationMapping, mapping_id)
    if not row or row.source_system != "parts":
        raise HTTPException(404, "Integration mapping not found")
    row.status = "inactive"
    snapshot = db.scalar(select(IntegrationSnapshotRecord).where(
        IntegrationSnapshotRecord.tenant_id == row.tenant_id,
        IntegrationSnapshotRecord.source_system == "parts",
        IntegrationSnapshotRecord.entity_type == row.entity_type,
        IntegrationSnapshotRecord.external_id == row.external_id,
    ))
    if snapshot:
        snapshot.status = "staged"
    audit_event(db, claims["sub"], "integration.mapping.deactivated", "integration_mapping", row.id,
                row.tenant_id, {"source_system": "parts", "entity_type": row.entity_type,
                "external_id": row.external_id, "internal_id": row.internal_id})
    db.commit()
    return {"deactivated": True, "id": str(row.id)}


class PartsSnapshotSyncInput(BaseModel):
    tenant_id: uuid.UUID
    limit: int = Field(default=100, ge=1, le=250)
    reset_cursor: bool = False


def _parts_snapshot(resource: str, after_id: int, limit: int) -> dict:
    secret = os.getenv("STATOUR_FINANCE_INTEGRATION_SECRET", "").strip()
    url = os.getenv("PARTS_SNAPSHOT_URL", "").strip()
    if not secret or not url:
        raise HTTPException(503, "Parts snapshot URL or shared integration secret is not configured")
    payload = {"resource": "sellers" if resource == "suppliers" else resource,
               "after_id": after_id, "limit": limit}
    raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode("utf-8")
    timestamp = str(int(time.time()))
    signature = hmac.new(secret.encode("utf-8"), timestamp.encode("ascii") + b"." + raw, hashlib.sha256).hexdigest()
    try:
        with httpx.Client(timeout=httpx.Timeout(30.0, connect=8.0), follow_redirects=False) as client:
            response = client.post(url, content=raw, headers={
                "Content-Type": "application/json",
                "X-Statour-Timestamp": timestamp,
                "X-Statour-Signature": signature,
            })
            response.raise_for_status()
            result = response.json()
    except httpx.HTTPStatusError as exc:
        raise HTTPException(502, f"Parts snapshot source returned HTTP {exc.response.status_code}")
    except (httpx.HTTPError, ValueError) as exc:
        raise HTTPException(502, f"Parts snapshot request failed: {type(exc).__name__}")
    if not isinstance(result, dict):
        raise HTTPException(502, "Parts snapshot response is not an object")
    return result


@app.post("/api/v1/platform/integrations/parts/sync/{resource}")
def sync_parts_snapshot(resource: Literal["customers", "sellers", "suppliers", "products", "orders", "payments"],
                        payload: PartsSnapshotSyncInput, claims: dict = Depends(platform_admin),
                        db: Session = Depends(db_session)):
    tenant = db.get(Tenant, payload.tenant_id)
    if not tenant or tenant.status != "active":
        raise HTTPException(404, "Active ERP tenant not found")
    configured_tenant = os.getenv("PARTS_INTEGRATION_TENANT_ID", "").strip()
    if not configured_tenant or configured_tenant != str(payload.tenant_id):
        raise HTTPException(409, "Configured Parts integration tenant does not match the selected ERP tenant")
    state = db.scalar(select(IntegrationSyncState).where(
        IntegrationSyncState.tenant_id == payload.tenant_id,
        IntegrationSyncState.source_system == "parts",
        IntegrationSyncState.resource == resource,
    ).with_for_update())
    if state is None:
        state = IntegrationSyncState(tenant_id=payload.tenant_id, source_system="parts",
                                     resource=resource, cursor=0, status="idle")
        db.add(state)
        db.flush()
    if state.status == "running":
        started = state.last_started_at
        if started and started.tzinfo is None:
            started = started.replace(tzinfo=timezone.utc)
        if started and (datetime.now(timezone.utc) - started).total_seconds() < 900:
            raise HTTPException(409, "A sync for this resource is already marked as running")
        stale_runs = db.scalars(select(IntegrationSyncRun).where(
            IntegrationSyncRun.tenant_id == payload.tenant_id,
            IntegrationSyncRun.source_system == "parts",
            IntegrationSyncRun.resource == resource,
            IntegrationSyncRun.status == "running",
        )).all()
        for stale_run in stale_runs:
            stale_run.status = "failed"
            stale_run.error_summary = "Recovered stale sync lease after 15 minutes without completion."
            stale_run.finished_at = datetime.now(timezone.utc)
    if payload.reset_cursor:
        state.cursor = 0
        state.status = "idle"
    cursor_before = state.cursor
    run = IntegrationSyncRun(tenant_id=payload.tenant_id, source_system="parts", resource=resource,
                             status="running", cursor_before=cursor_before, cursor_after=cursor_before,
                             started_at=datetime.now(timezone.utc))
    db.add(run)
    state.status = "running"
    state.last_started_at = run.started_at
    state.last_error = ""
    db.commit()
    try:
        result = _parts_snapshot(resource, cursor_before, payload.limit)
        if resource == "suppliers":
            source_rows = result.get("supplier_entities", [])
            next_cursor = int(result.get("supplier_next_after_id", cursor_before))
            entity_type = "supplier"
        else:
            source_rows = result.get("items", [])
            next_cursor = int(result.get("next_after_id", cursor_before))
            entity_type = {"customers": "customer", "sellers": "seller", "products": "product",
                           "orders": "order", "payments": "payment"}[resource]
        if not isinstance(source_rows, list):
            raise ValueError("Parts snapshot items field is not an array")
        applied = 0
        for source_row in source_rows:
            external_id = str(source_row.get("external_id") or "").strip()
            if not external_id:
                continue
            try:
                source_cursor = int(external_id)
            except ValueError:
                source_cursor = next_cursor
            record = db.scalar(select(IntegrationSnapshotRecord).where(
                IntegrationSnapshotRecord.tenant_id == payload.tenant_id,
                IntegrationSnapshotRecord.source_system == "parts",
                IntegrationSnapshotRecord.entity_type == entity_type,
                IntegrationSnapshotRecord.external_id == external_id,
            ))
            if record is None:
                record = IntegrationSnapshotRecord(
                    tenant_id=payload.tenant_id, source_system="parts", entity_type=entity_type,
                    external_id=external_id, source_cursor=source_cursor, payload=source_row, status="staged",
                )
                db.add(record)
            else:
                record.source_cursor = source_cursor
                record.payload = source_row
                record.last_seen_at = datetime.now(timezone.utc)
            mapping = db.scalar(select(IntegrationMapping).where(
                IntegrationMapping.tenant_id == payload.tenant_id,
                IntegrationMapping.source_system == "parts",
                IntegrationMapping.entity_type == entity_type,
                IntegrationMapping.external_id == external_id,
                IntegrationMapping.status == "active",
            ))
            record.status = "mapped" if mapping else "staged"
            applied += 1
        run.fetched_count = len(source_rows)
        run.applied_count = applied
        run.failed_count = max(0, len(source_rows) - applied)
        run.cursor_after = next_cursor
        run.status = "succeeded"
        run.finished_at = datetime.now(timezone.utc)
        state.cursor = next_cursor
        state.status = "idle" if not result.get("has_more" if resource != "suppliers" else "supplier_has_more") else "ready"
        state.last_succeeded_at = run.finished_at
        state.last_error = ""
        audit_event(db, claims["sub"], "integration.snapshot.imported", "integration_sync_run", run.id,
                    payload.tenant_id, {"resource": resource, "fetched": run.fetched_count,
                                        "applied": run.applied_count, "cursor_before": cursor_before,
                                        "cursor_after": next_cursor, "reset_cursor": payload.reset_cursor})
        db.commit()
        return {"run_id": str(run.id), "resource": resource, "status": run.status,
                "fetched_count": run.fetched_count, "applied_count": run.applied_count,
                "failed_count": run.failed_count, "cursor_before": cursor_before,
                "cursor_after": next_cursor, "has_more": bool(result.get(
                    "supplier_has_more" if resource == "suppliers" else "has_more", False))}
    except HTTPException as exc:
        db.rollback()
        failed_run = db.get(IntegrationSyncRun, run.id)
        failed_state = db.get(IntegrationSyncState, state.id)
        if failed_run:
            failed_run.status = "failed"
            failed_run.error_summary = exc.detail[:1000]
            failed_run.finished_at = datetime.now(timezone.utc)
        if failed_state:
            failed_state.status = "failed"
            failed_state.last_error = exc.detail[:1000]
        db.commit()
        raise
    except Exception as exc:
        db.rollback()
        failed_run = db.get(IntegrationSyncRun, run.id)
        failed_state = db.get(IntegrationSyncState, state.id)
        summary = f"{type(exc).__name__}: {exc}"[:1000]
        if failed_run:
            failed_run.status = "failed"
            failed_run.error_summary = summary
            failed_run.finished_at = datetime.now(timezone.utc)
        if failed_state:
            failed_state.status = "failed"
            failed_state.last_error = summary
        db.commit()
        raise HTTPException(502, "Parts snapshot could not be applied; cursor was not advanced")


@app.post("/api/v1/platform/integrations/parts/records/{record_id}/apply-order")
def apply_parts_order_record(record_id: uuid.UUID, claims: dict = Depends(platform_admin),
                             db: Session = Depends(db_session)):
    record = db.get(IntegrationSnapshotRecord, record_id)
    if not record or record.source_system != "parts" or record.entity_type != "order":
        raise HTTPException(404, "Staged Parts order record not found")
    if record.status == "applied":
        mapping = db.scalar(select(IntegrationMapping).where(
            IntegrationMapping.tenant_id == record.tenant_id,
            IntegrationMapping.source_system == "parts",
            IntegrationMapping.entity_type == "order",
            IntegrationMapping.external_id == record.external_id,
            IntegrationMapping.status == "active",
        ))
        return {"record_id": str(record.id), "external_id": record.external_id,
                "internal_id": mapping.internal_id if mapping else None,
                "status": "applied", "duplicate": True}
    if record.status not in {"staged", "mapped"}:
        raise HTTPException(409, "Only staged or mapped Parts orders can be invoiced")
    tenant = db.get(Tenant, record.tenant_id)
    if not tenant or tenant.status != "active":
        raise HTTPException(404, "Active ERP tenant not found")
    configured_tenant = os.getenv("PARTS_INTEGRATION_TENANT_ID", "").strip()
    if not configured_tenant or configured_tenant != str(record.tenant_id):
        raise HTTPException(409, "Configured Parts integration tenant does not match the staged order tenant")
    data = record.payload or {}
    order_status = str(data.get("status") or "").strip().upper()
    if order_status not in {"CONFIRMED", "PAID", "PROCESSING", "COMPLETED", "FULFILLED"}:
        raise HTTPException(409, "Only confirmed, paid or processing Parts orders can become ERP invoices")
    customer_external_id = str(data.get("customer_external_id") or "").strip()
    if not customer_external_id:
        raise HTTPException(409, "Sanitized Parts customer reference is missing; order cannot be invoiced")
    customer_mapping = db.scalar(select(IntegrationMapping).where(
        IntegrationMapping.tenant_id == record.tenant_id,
        IntegrationMapping.source_system == "parts",
        IntegrationMapping.entity_type == "customer",
        IntegrationMapping.external_id == customer_external_id,
        IntegrationMapping.status == "active",
    ))
    if not customer_mapping:
        raise HTTPException(409, "Active ERP customer mapping is required before invoicing this order")
    try:
        source_amount = Decimal(str(data.get("total", "")))
        multiplier = int(os.getenv("PARTS_ORDER_AMOUNT_MULTIPLIER", "").strip())
        amount_minor_decimal = source_amount * multiplier
        if not source_amount.is_finite() or source_amount <= 0 or multiplier <= 0:
            raise ValueError("invalid amount or multiplier")
        if amount_minor_decimal != amount_minor_decimal.to_integral_value():
            raise ValueError("amount conversion is not an integer minor-unit value")
        amount_minor = int(amount_minor_decimal)
    except (InvalidOperation, ValueError, TypeError):
        raise HTTPException(422, "Order amount or PARTS_ORDER_AMOUNT_MULTIPLIER is missing or invalid")
    currency = os.getenv("PARTS_ORDER_CURRENCY", "").strip().upper()
    receivable_code = os.getenv("PARTS_AR_ACCOUNT_CODE", "").strip()
    revenue_code = os.getenv("PARTS_REVENUE_ACCOUNT_CODE", "").strip()
    if len(currency) != 3 or not receivable_code or not revenue_code:
        raise HTTPException(503, "Parts invoice currency and receivable/revenue account codes must be configured")
    try:
        invoice_date = datetime.fromisoformat(str(data.get("created_at")).replace("Z", "+00:00")).date()
    except (ValueError, TypeError):
        raise HTTPException(422, "Parts order creation date is required for invoice dating")
    finance_url = os.getenv("FINANCE_API_URL", "").strip().rstrip("/")
    service_token = os.getenv("ERP_INTERNAL_SERVICE_TOKEN", "").strip()
    if not finance_url or not service_token:
        raise HTTPException(503, "Private Finance service connection is not configured")
    request_payload = {
        "tenant_id": str(record.tenant_id),
        "order_external_id": record.external_id,
        "customer_external_id": customer_external_id,
        "amount_minor": amount_minor,
        "currency": currency,
        "invoice_date": invoice_date.isoformat(),
        "invoice_number": f"ST-{record.external_id}",
        "idempotency_key": f"parts-order-invoice:{record.external_id}",
        "receivable_account_code": receivable_code,
        "revenue_account_code": revenue_code,
    }
    try:
        with httpx.Client(timeout=httpx.Timeout(15.0, connect=5.0), follow_redirects=False) as client:
            response = client.post(finance_url + "/internal/v1/integrations/parts/orders/invoices",
                json=request_payload, headers={
                    "X-Tenant-ID": str(record.tenant_id),
                    "X-ERP-Service-Token": service_token,
                })
            if response.status_code in {409, 422}:
                raise HTTPException(response.status_code, "ERP Finance rejected the Parts order invoice; verify customer mapping, amount and account configuration")
            response.raise_for_status()
            result = response.json()
    except HTTPException:
        raise
    except httpx.HTTPStatusError as exc:
        raise HTTPException(502, f"ERP Finance returned HTTP {exc.response.status_code}")
    except (httpx.HTTPError, ValueError):
        raise HTTPException(502, "ERP Finance order invoice creation failed")
    invoice_id = str(result.get("id") or "")
    if not invoice_id:
        raise HTTPException(502, "ERP Finance did not return an invoice identifier")
    mapping = db.scalar(select(IntegrationMapping).where(
        IntegrationMapping.tenant_id == record.tenant_id,
        IntegrationMapping.source_system == "parts",
        IntegrationMapping.entity_type == "order",
        IntegrationMapping.external_id == record.external_id,
    ))
    if mapping and mapping.status == "active" and mapping.internal_id != invoice_id:
        raise HTTPException(409, "Existing Parts order mapping points to a different ERP invoice")
    if mapping:
        mapping.internal_id = invoice_id
        mapping.status = "active"
        mapping.metadata_json = {"invoice_status": result.get("status", "DRAFT"),
                                 "amount_minor": amount_minor, "currency": currency}
    else:
        db.add(IntegrationMapping(
            tenant_id=record.tenant_id, source_system="parts", entity_type="order",
            external_id=record.external_id, internal_id=invoice_id,
            metadata_json={"invoice_status": result.get("status", "DRAFT"),
                           "amount_minor": amount_minor, "currency": currency},
            status="active",
        ))
    record.status = "applied"
    audit_event(db, claims["sub"], "integration.order.invoiced", "integration_snapshot_record",
                record.id, record.tenant_id, {"external_id": record.external_id,
                "invoice_id": invoice_id, "amount_minor": amount_minor, "currency": currency,
                "invoice_status": result.get("status", "DRAFT")})
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "ERP invoice is already mapped to another Parts order")
    return {"record_id": str(record.id), "external_id": record.external_id,
            "internal_id": invoice_id, "invoice_status": result.get("status", "DRAFT"),
            "amount_minor": amount_minor, "currency": currency,
            "status": "applied", "duplicate": bool(result.get("duplicate"))}


@app.post("/api/v1/platform/integrations/parts/records/{record_id}/apply-product")
def apply_parts_product_record(record_id: uuid.UUID, claims: dict = Depends(platform_admin),
                               db: Session = Depends(db_session)):
    record = db.get(IntegrationSnapshotRecord, record_id)
    if not record or record.source_system != "parts" or record.entity_type != "product":
        raise HTTPException(404, "Staged Parts product record not found")
    tenant = db.get(Tenant, record.tenant_id)
    if not tenant or tenant.status != "active":
        raise HTTPException(404, "Active ERP tenant not found")
    configured_tenant = os.getenv("PARTS_INTEGRATION_TENANT_ID", "").strip()
    if not configured_tenant or configured_tenant != str(record.tenant_id):
        raise HTTPException(409, "Configured Parts integration tenant does not match the staged product tenant")
    data = record.payload or {}
    sku = str(data.get("sku") or "").strip()
    name = str(data.get("name") or "").strip()
    unit = str(data.get("unit") or "piece").strip()
    if not sku or not name:
        raise HTTPException(422, "Parts product must have a non-empty SKU and name before it can be applied")
    mapping = db.scalar(select(IntegrationMapping).where(
        IntegrationMapping.tenant_id == record.tenant_id,
        IntegrationMapping.source_system == "parts",
        IntegrationMapping.entity_type == "product",
        IntegrationMapping.external_id == record.external_id,
    ))
    if mapping and mapping.status == "active":
        old_sku = str((mapping.metadata_json or {}).get("sku") or "")
        if old_sku and old_sku != sku:
            raise HTTPException(409, "Parts SKU changed; an explicit SKU remapping workflow is required")
    inventory_url = os.getenv("INVENTORY_API_URL", "").strip().rstrip("/")
    service_token = os.getenv("ERP_INTERNAL_SERVICE_TOKEN", "").strip()
    if not inventory_url or not service_token:
        raise HTTPException(503, "Private Inventory service connection is not configured")
    request_payload = {
        "tenant_id": str(record.tenant_id), "external_id": record.external_id,
        "sku": sku, "name": name, "unit": unit,
        "is_active": bool(data.get("is_active", True)),
        "update_existing": bool(mapping and mapping.status == "active"),
        "expected_item_id": mapping.internal_id if mapping and mapping.status == "active" else None,
    }
    try:
        with httpx.Client(timeout=httpx.Timeout(15.0, connect=5.0), follow_redirects=False) as client:
            response = client.post(inventory_url + "/internal/v1/integrations/parts/products",
                json=request_payload, headers={
                    "X-Tenant-ID": str(record.tenant_id),
                    "X-ERP-Service-Token": service_token,
                })
            if response.status_code == 409:
                raise HTTPException(409, "ERP inventory rejected the product because its unit or mapping conflicts")
            if response.status_code == 422:
                raise HTTPException(422, "ERP inventory only accepts supported piece-based SKU records")
            response.raise_for_status()
            result = response.json()
    except HTTPException:
        raise
    except httpx.HTTPStatusError as exc:
        raise HTTPException(502, f"ERP inventory returned HTTP {exc.response.status_code}")
    except (httpx.HTTPError, ValueError) as exc:
        raise HTTPException(502, f"ERP inventory product import failed: {type(exc).__name__}")
    internal_id = str(result.get("item_id") or "")
    if not internal_id:
        raise HTTPException(502, "ERP inventory did not return an item identifier")
    if mapping and mapping.status == "active" and mapping.internal_id != internal_id:
        raise HTTPException(409, "Existing Parts product mapping points to a different ERP item; manual review is required")
    if mapping:
        mapping.internal_id = internal_id
        mapping.metadata_json = {"sku": sku, "unit": unit, "source_name": name}
        mapping.status = "active"
    else:
        mapping = IntegrationMapping(
            tenant_id=record.tenant_id, source_system="parts", entity_type="product",
            external_id=record.external_id, internal_id=internal_id,
            metadata_json={"sku": sku, "unit": unit, "source_name": name}, status="active",
        )
        db.add(mapping)
    record.status = "mapped"
    audit_event(db, claims["sub"], "integration.product.applied", "integration_snapshot_record",
                record.id, record.tenant_id, {"external_id": record.external_id, "sku": sku,
                                              "internal_id": internal_id, "created": bool(result.get("created"))})
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "ERP item is already mapped to a different Parts product")
    return {"record_id": str(record.id), "external_id": record.external_id,
            "internal_id": internal_id, "sku": sku, "created": bool(result.get("created")),
            "status": "mapped"}


@app.get("/api/v1/platform/integrations/parts/records")
def list_parts_snapshot_records(tenant_id: uuid.UUID, entity_type: str | None = None,
                                status: str | None = None, limit: int = 100,
                                _: dict = Depends(platform_admin), db: Session = Depends(db_session)):
    limit = max(1, min(limit, 250))
    query = select(IntegrationSnapshotRecord).where(
        IntegrationSnapshotRecord.tenant_id == tenant_id,
        IntegrationSnapshotRecord.source_system == "parts",
    )
    if entity_type:
        query = query.where(IntegrationSnapshotRecord.entity_type == entity_type)
    if status:
        query = query.where(IntegrationSnapshotRecord.status == status)
    rows = db.scalars(query.order_by(IntegrationSnapshotRecord.last_seen_at.desc()).limit(limit)).all()
    return [{"id": str(x.id), "entity_type": x.entity_type, "external_id": x.external_id,
             "source_cursor": x.source_cursor, "status": x.status, "payload": x.payload,
             "last_seen_at": x.last_seen_at.isoformat()} for x in rows]


class WorkflowTaskCreate(BaseModel):
    title: str = Field(min_length=2, max_length=240)
    description: str = Field(default="", max_length=4000)
    assignee_subject: str | None = Field(default=None, min_length=8, max_length=160)
    priority: str = Field(default="normal", pattern=r"^(low|normal|high|urgent)$")
    due_at: datetime | None = None
    source_system: str | None = Field(default=None, max_length=80)
    source_ref: str | None = Field(default=None, max_length=180)


class WorkflowTaskUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: str | None = Field(default=None, pattern=r"^(open|in_progress|blocked|completed|cancelled)$")
    priority: str | None = Field(default=None, pattern=r"^(low|normal|high|urgent)$")
    assignee_subject: str | None = Field(default=None, min_length=8, max_length=160)
    due_at: datetime | None = None


def tenant_workflow_context(x_tenant_id: str | None = Header(default=None, alias="X-Tenant-ID"),
                             claims: dict = Depends(current_user),
                             db: Session = Depends(db_session)):
    try:
        tenant_id = uuid.UUID(str(x_tenant_id))
    except (ValueError, TypeError, AttributeError):
        raise HTTPException(400, "A valid X-Tenant-ID is required")
    tenant = db.get(Tenant, tenant_id)
    membership = db.scalar(select(TenantMembership).where(
        TenantMembership.tenant_id == tenant_id,
        TenantMembership.subject == claims["sub"],
        TenantMembership.active.is_(True)
    ))
    if not tenant or tenant.status != "active" or not membership:
        raise HTTPException(403, "Active tenant membership is required")
    return tenant_id, membership, claims


def ensure_task_assignee(db: Session, tenant_id: uuid.UUID, subject: str | None):
    if subject is None:
        return
    member = db.scalar(select(TenantMembership).where(
        TenantMembership.tenant_id == tenant_id,
        TenantMembership.subject == subject,
        TenantMembership.active.is_(True)
    ))
    if not member:
        raise HTTPException(422, "Assignee must be an active member of this company")


def task_payload(task: WorkflowTask):
    return {
        "id": str(task.id), "tenant_id": str(task.tenant_id),
        "title": task.title, "description": task.description,
        "status": task.status, "priority": task.priority,
        "assignee_subject": task.assignee_subject, "created_by": task.created_by,
        "due_at": task.due_at.isoformat() if task.due_at else None,
        "source_system": task.source_system, "source_ref": task.source_ref,
        "completed_at": task.completed_at.isoformat() if task.completed_at else None,
        "escalated_at": task.escalated_at.isoformat() if task.escalated_at else None,
        "created_at": task.created_at.isoformat(), "updated_at": task.updated_at.isoformat()
    }


TASK_TRANSITIONS = {
    "open": {"in_progress", "blocked", "completed", "cancelled"},
    "in_progress": {"open", "blocked", "completed", "cancelled"},
    "blocked": {"open", "in_progress", "cancelled"},
    "completed": set(),
    "cancelled": set(),
}


def escalate_overdue_tasks(db: Session, now: datetime | None = None) -> list[WorkflowTask]:
    """Escalate each overdue open task once; safe for repeated scheduler invocations."""
    now = now or datetime.now(timezone.utc)
    priority_next = {"low": "normal", "normal": "high", "high": "urgent", "urgent": "urgent"}
    rows = db.scalars(select(WorkflowTask).where(
        WorkflowTask.due_at.is_not(None), WorkflowTask.due_at < now,
        WorkflowTask.status.in_({"open", "in_progress", "blocked"}),
        WorkflowTask.escalated_at.is_(None),
    ).with_for_update()).all()
    for row in rows:
        previous = row.priority
        row.priority = priority_next.get(row.priority, "urgent")
        row.escalated_at = now
        audit_event(db, "system:workflow-sla", "workflow.task.sla_escalated",
                    "workflow_task", row.id, row.tenant_id,
                    {"previous_priority": previous, "priority": row.priority,
                     "due_at": row.due_at.isoformat() if row.due_at else None})
    if rows:
        db.commit()
    return rows


@app.post("/internal/v1/workflow/escalate-overdue")
def run_workflow_sla_escalation(x_erp_service_token: str | None = Header(default=None),
                                db: Session = Depends(db_session)):
    if not x_erp_service_token or not secrets.compare_digest(x_erp_service_token, SERVICE_TOKEN):
        raise HTTPException(401, "Service authentication failed")
    rows = escalate_overdue_tasks(db)
    return {"escalated": len(rows), "tasks": [task_payload(row) for row in rows]}

@app.get("/api/v1/workflow/tasks")
def list_workflow_tasks(status: str | None = None, assignee: str | None = None,
                        limit: int = 100, context=Depends(tenant_workflow_context),
                        db: Session = Depends(db_session)):
    tenant_id, membership, claims = context
    if status and status not in TASK_TRANSITIONS:
        raise HTTPException(422, "Invalid task status")
    limit = max(1, min(limit, 250))
    query = select(WorkflowTask).where(WorkflowTask.tenant_id == tenant_id)
    if status:
        query = query.where(WorkflowTask.status == status)
    if assignee == "me":
        query = query.where(WorkflowTask.assignee_subject == claims["sub"])
    elif assignee:
        query = query.where(WorkflowTask.assignee_subject == assignee)
    rows = db.scalars(query.order_by(desc(WorkflowTask.created_at)).limit(limit)).all()
    return [task_payload(row) for row in rows]


@app.post("/api/v1/workflow/tasks", status_code=201)
def create_workflow_task(payload: WorkflowTaskCreate,
                         context=Depends(tenant_workflow_context),
                         db: Session = Depends(db_session)):
    tenant_id, membership, claims = context
    ensure_task_assignee(db, tenant_id, payload.assignee_subject)
    if bool(payload.source_system) != bool(payload.source_ref):
        raise HTTPException(422, "source_system and source_ref must be supplied together")
    if payload.source_system and payload.source_ref:
        existing = db.scalar(select(WorkflowTask).where(
            WorkflowTask.tenant_id == tenant_id,
            WorkflowTask.source_system == payload.source_system,
            WorkflowTask.source_ref == payload.source_ref
        ))
        if existing:
            return {**task_payload(existing), "duplicate": True}
    row = WorkflowTask(
        tenant_id=tenant_id, title=payload.title.strip(),
        description=payload.description, priority=payload.priority,
        assignee_subject=payload.assignee_subject, created_by=claims["sub"],
        due_at=payload.due_at, source_system=payload.source_system,
        source_ref=payload.source_ref
    )
    db.add(row)
    db.flush()
    audit_event(db, claims["sub"], "workflow.task.created", "workflow_task", row.id,
                tenant_id, {"priority": row.priority, "assignee_subject": row.assignee_subject,
                            "source_system": row.source_system})
    db.commit()
    db.refresh(row)
    return task_payload(row)


@app.patch("/api/v1/workflow/tasks/{task_id}")
def update_workflow_task(task_id: uuid.UUID, payload: WorkflowTaskUpdate,
                         context=Depends(tenant_workflow_context),
                         db: Session = Depends(db_session)):
    tenant_id, membership, claims = context
    row = db.scalar(select(WorkflowTask).where(
        WorkflowTask.id == task_id, WorkflowTask.tenant_id == tenant_id
    ))
    if not row:
        raise HTTPException(404, "Workflow task not found")
    is_manager = membership.role in {"owner", "admin"}
    if not is_manager and row.assignee_subject != claims["sub"]:
        raise HTTPException(403, "Only the assignee or a company administrator can update this task")
    changes = payload.model_dump(exclude_unset=True)
    if "assignee_subject" in changes:
        ensure_task_assignee(db, tenant_id, changes["assignee_subject"])
    if "status" in changes and changes["status"] != row.status:
        if changes["status"] not in TASK_TRANSITIONS[row.status]:
            raise HTTPException(409, f"Task cannot move from {row.status} to {changes['status']}")
        row.status = changes["status"]
        row.completed_at = datetime.now(timezone.utc) if row.status == "completed" else None
    for field in ("priority", "assignee_subject", "due_at"):
        if field in changes:
            setattr(row, field, changes[field])
    audit_event(db, claims["sub"], "workflow.task.updated", "workflow_task", row.id,
                tenant_id, {"changed_fields": sorted(changes), "status": row.status})
    db.commit()
    db.refresh(row)
    return task_payload(row)





class PartsCommerceEvent(BaseModel):
    event_id: str = Field(min_length=8, max_length=160)
    event_type: str = Field(pattern=r"^commerce\.(payment\.(confirmed|refunded)|order\.fulfilled)$")
    tenant_id: uuid.UUID
    order_id: str | int
    amount_minor: int | None = Field(default=None, ge=0)
    currency: str = Field(default="IRR", min_length=3, max_length=3)


def resolve_parts_workflow_assignee(db: Session, tenant_id: uuid.UUID, event_type: str) -> str | None:
    """Route commerce work to the first active tenant member with the relevant role."""
    role_order = {
        "commerce.payment.confirmed": ("inventory", "admin", "owner"),
        "commerce.order.fulfilled": ("finance", "admin", "owner"),
        "commerce.payment.refunded": ("finance", "admin", "owner"),
    }.get(event_type, ("admin", "owner"))
    for role in role_order:
        subject = db.scalar(select(TenantMembership.subject).where(
            TenantMembership.tenant_id == tenant_id,
            TenantMembership.active.is_(True),
            TenantMembership.role == role,
        ).order_by(TenantMembership.created_at, TenantMembership.subject).limit(1))
        if subject:
            return subject
    return None


@app.post("/internal/v1/integrations/parts/events")
def parts_commerce_workflow_event(
    payload: PartsCommerceEvent,
    x_erp_service_token: str | None = Header(default=None),
    db: Session = Depends(db_session),
):
    if not x_erp_service_token or not secrets.compare_digest(x_erp_service_token, SERVICE_TOKEN):
        raise HTTPException(401, "Service authentication failed")
    tenant = db.get(Tenant, payload.tenant_id)
    if not tenant or tenant.status != "active":
        raise HTTPException(404, "Active ERP tenant not found")
    order_ref = str(payload.order_id)
    if payload.event_type == "commerce.payment.confirmed":
        title = f"پیگیری آماده‌سازی سفارش قطعه‌یار #{order_ref}"
        description = "پرداخت سفارش در قطعه‌یار تأیید شده است. وضعیت آماده‌سازی، موجودی و ارسال را بررسی کنید."
        priority = "high"
    elif payload.event_type == "commerce.order.fulfilled":
        title = f"بررسی تسویه فروشنده سفارش #{order_ref}"
        description = "سفارش قطعه‌یار تحویل/تکمیل شده است. سهم فروشنده و کارمزد پلتفرم را برای تسویه بررسی کنید."
        priority = "normal"
    else:
        title = f"بررسی بازپرداخت سفارش قطعه‌یار #{order_ref}"
        description = "رویداد بازپرداخت دریافت شده است. وضعیت مالی و ارتباط آن با تحویل سفارش را بررسی کنید."
        priority = "urgent"
    existing = db.scalar(select(WorkflowTask).where(
        WorkflowTask.tenant_id == payload.tenant_id,
        WorkflowTask.source_system == "parts",
        WorkflowTask.source_ref == payload.event_id
    ))
    if existing:
        return {**task_payload(existing), "duplicate": True}
    sla_hours = {"urgent": 1, "high": 4, "normal": 24}
    assignee = resolve_parts_workflow_assignee(db, payload.tenant_id, payload.event_type)
    row = WorkflowTask(
        tenant_id=payload.tenant_id, title=title, description=description,
        priority=priority, status="open", assignee_subject=assignee,
        created_by="system:parts-integration",
        due_at=datetime.now(timezone.utc) + timedelta(hours=sla_hours[priority]),
        source_system="parts", source_ref=payload.event_id,
    )
    db.add(row)
    db.flush()
    audit_event(db, "system:parts-integration", "workflow.task.created",
                "workflow_task", row.id, payload.tenant_id,
                {"source_system": "parts", "event_type": payload.event_type,
                 "event_id": payload.event_id, "order_id": order_ref,
                 "assignee_subject": assignee})
    db.commit()
    db.refresh(row)
    return task_payload(row)




@app.get("/api/v1/platform/audit-events")
def list_audit_events(tenant_id: uuid.UUID | None = None, limit: int = 100,
                      _: dict = Depends(platform_admin), db: Session = Depends(db_session)):
    limit = max(1, min(limit, 250))
    query = select(AuditEvent)
    if tenant_id is not None:
        query = query.where(AuditEvent.tenant_id == tenant_id)
    rows = db.scalars(query.order_by(AuditEvent.created_at.desc()).limit(limit)).all()
    return [{"id": str(x.id), "tenant_id": str(x.tenant_id) if x.tenant_id else None,
             "actor_subject": x.actor_subject, "action": x.action,
             "resource_type": x.resource_type, "resource_id": x.resource_id,
             "details": x.details, "created_at": x.created_at.isoformat()} for x in rows]
