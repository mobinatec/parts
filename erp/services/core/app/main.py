import os
import secrets
import uuid
import json
import time
import hmac
import hashlib
from datetime import datetime, timezone
from typing import Generator, Literal

import jwt
from fastapi import Depends, FastAPI, Header, HTTPException
from jwt import PyJWKClient
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError
import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from .database import SessionLocal, engine
from .models import Base, Tenant, TenantMembership, AuditEvent, IntegrationMapping, IntegrationSyncState, IntegrationSyncRun, IntegrationSnapshotRecord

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



@app.get("/api/v1/platform/integrations/parts/status")
def parts_integration_status(_: dict = Depends(platform_admin), db: Session = Depends(db_session)):
    """Expose readiness booleans only; never return integration secrets or credentials."""
    tenants = db.scalars(select(Tenant).where(Tenant.status == "active")).all()
    states = db.scalars(select(IntegrationSyncState).where(IntegrationSyncState.source_system == "parts")).all()
    runs = db.scalars(select(IntegrationSyncRun).where(IntegrationSyncRun.source_system == "parts").order_by(IntegrationSyncRun.created_at.desc()).limit(20)).all()
    return {
        "source_system": "parts",
        "secret_configured": bool(os.getenv("STATOUR_FINANCE_INTEGRATION_SECRET", "").strip()),
        "tenant_configured": bool(os.getenv("PARTS_INTEGRATION_TENANT_ID", "").strip()),
        "stock_projection_enabled": os.getenv("PARTS_STOCK_PROJECTION_ENABLED", "false").strip().lower() in {"1", "true", "yes"},
        "stock_projection_target_configured": bool(os.getenv("PARTS_STOCK_PROJECTION_URL", "").strip()),
        "snapshot_source_configured": bool(os.getenv("PARTS_SNAPSHOT_URL", "").strip()),
        "staged_records": db.query(IntegrationSnapshotRecord).filter(
            IntegrationSnapshotRecord.source_system == "parts",
            IntegrationSnapshotRecord.status == "staged",
        ).count(),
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
        expected_source_resource = "sellers" if resource == "suppliers" else resource
        if result.get("resource") != expected_source_resource:
            raise ValueError("Parts snapshot resource does not match the requested resource")
        if resource == "suppliers":
            source_rows = result.get("supplier_entities", [])
            next_cursor = int(result.get("supplier_next_after_id", cursor_before))
            has_more = bool(result.get("supplier_has_more", False))
            entity_type = "supplier"
        else:
            source_rows = result.get("items", [])
            next_cursor = int(result.get("next_after_id", cursor_before))
            has_more = bool(result.get("has_more", False))
            entity_type = {"customers": "customer", "sellers": "seller", "products": "product",
                           "orders": "order", "payments": "payment"}[resource]
        if not isinstance(source_rows, list):
            raise ValueError("Parts snapshot items field is not an array")
        if next_cursor < cursor_before:
            raise ValueError("Parts snapshot cursor moved backwards")
        if not source_rows and next_cursor != cursor_before:
            raise ValueError("Empty Parts snapshot page attempted to advance its cursor")
        if not source_rows and has_more:
            raise ValueError("Parts snapshot reported more rows without making cursor progress")

        applied = 0
        failed = 0
        errors = []
        seen_external_ids = set()
        previous_source_cursor = cursor_before
        for index, source_row in enumerate(source_rows):
            if not isinstance(source_row, dict):
                failed += 1
                errors.append(f"row {index + 1}: record is not an object")
                continue
            external_id = str(source_row.get("external_id") or "").strip()
            if not external_id:
                failed += 1
                errors.append(f"row {index + 1}: missing external_id")
                continue
            if external_id in seen_external_ids:
                failed += 1
                errors.append(f"row {index + 1}: duplicate external_id {external_id}")
                continue
            seen_external_ids.add(external_id)
            try:
                source_cursor = int(external_id)
            except ValueError:
                failed += 1
                errors.append(f"row {index + 1}: external_id is not a numeric source cursor")
                continue
            if source_cursor <= previous_source_cursor or source_cursor > next_cursor:
                failed += 1
                errors.append(f"row {index + 1}: external_id is outside the page cursor range")
                continue
            previous_source_cursor = source_cursor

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

        if source_rows:
            try:
                last_source_cursor = int(str(source_rows[-1].get("external_id") or ""))
            except (AttributeError, TypeError, ValueError):
                last_source_cursor = None
            if last_source_cursor != next_cursor:
                failed += 1
                errors.append("page cursor does not match the last source record")
        if has_more and len(source_rows) < payload.limit:
            failed += 1
            errors.append("source reported more rows than were returned for this page")

        run.fetched_count = len(source_rows)
        run.applied_count = applied
        run.failed_count = failed
        run.finished_at = datetime.now(timezone.utc)
        if failed:
            run.status = "partial"
            run.cursor_after = cursor_before
            run.error_summary = "; ".join(errors[:10])[:1000]
            state.status = "partial"
            state.last_error = run.error_summary
        else:
            run.status = "succeeded"
            run.cursor_after = next_cursor
            state.cursor = next_cursor
            state.status = "ready" if has_more else "idle"
            state.last_succeeded_at = run.finished_at
            state.last_error = ""
        audit_event(db, claims["sub"], "integration.snapshot.imported", "integration_sync_run", run.id,
                    payload.tenant_id, {"resource": resource, "status": run.status,
                                        "fetched": run.fetched_count, "applied": run.applied_count,
                                        "failed": run.failed_count, "cursor_before": cursor_before,
                                        "cursor_after": run.cursor_after})
        db.commit()
        return {"run_id": str(run.id), "resource": resource, "status": run.status,
                "fetched_count": run.fetched_count, "applied_count": run.applied_count,
                "failed_count": run.failed_count, "errors": errors[:20],
                "cursor_before": cursor_before, "cursor_after": run.cursor_after,
                "has_more": has_more or bool(failed)}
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
