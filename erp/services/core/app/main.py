import os
import secrets
import uuid
from typing import Generator

import jwt
from fastapi import Depends, FastAPI, Header, HTTPException
from jwt import PyJWKClient
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .database import SessionLocal, engine
from .models import Base, Tenant, TenantMembership, AuditEvent, WorkflowTask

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

class TenantUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=180)
    slug: str | None = Field(default=None, min_length=2, max_length=80, pattern=r"^[a-z0-9][a-z0-9-]+$")
    status: str | None = Field(default=None, pattern=r"^(active|inactive)$")


@app.patch("/api/v1/platform/tenants/{tenant_id}")
def update_tenant(tenant_id: uuid.UUID, payload: TenantUpdate,
                  claims: dict = Depends(platform_admin), db: Session = Depends(db_session)):
    row = db.get(Tenant, tenant_id)
    if not row:
        raise HTTPException(404, "Tenant not found")
    changes = payload.model_dump(exclude_unset=True)
    if not changes:
        raise HTTPException(400, "No tenant changes supplied")
    for key, value in changes.items():
        setattr(row, key, value.strip() if isinstance(value, str) and key in {"name", "slug"} else value)
    audit_event(db, claims["sub"], "tenant.updated", "tenant", row.id, row.id, changes)
    try:
        db.commit()
        db.refresh(row)
    except Exception:
        db.rollback()
        raise HTTPException(409, "Tenant update conflicts with existing data")
    return {"id": str(row.id), "slug": row.slug, "name": row.name, "status": row.status}


@app.delete("/api/v1/platform/tenants/{tenant_id}")
def deactivate_tenant(tenant_id: uuid.UUID, claims: dict = Depends(platform_admin),
                      db: Session = Depends(db_session)):
    row = db.get(Tenant, tenant_id)
    if not row:
        raise HTTPException(404, "Tenant not found")
    if row.status != "inactive":
        row.status = "inactive"
        audit_event(db, claims["sub"], "tenant.deactivated", "tenant", row.id, row.id,
                    {"status": "inactive", "mode": "soft-delete"})
        db.commit()
    return {"id": str(row.id), "status": row.status, "deactivated": True}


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
def list_tenant_members(tenant_id: uuid.UUID, claims: dict = Depends(platform_admin),
                        db: Session = Depends(db_session)):
    """List every membership for a tenant for the platform administration UI."""
    tenant = db.get(Tenant, tenant_id)
    if not tenant:
        raise HTTPException(404, "Tenant not found")
    rows = db.scalars(
        select(TenantMembership)
        .where(TenantMembership.tenant_id == tenant_id)
        .order_by(TenantMembership.created_at.asc())
    ).all()
    return [{
        "id": str(row.id),
        "tenant_id": str(row.tenant_id),
        "subject": row.subject,
        "role": row.role,
        "active": row.active,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    } for row in rows]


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


@app.post("/api/v1/platform/tenants/{tenant_id}/claim-owner")
def claim_tenant_owner(tenant_id: uuid.UUID, claims: dict = Depends(platform_admin), db: Session = Depends(db_session)):
    """Ensure platform admins can enter every tenant without replacing its owner."""
    tenant = db.get(Tenant, tenant_id)
    if not tenant or tenant.status != "active":
        raise HTTPException(404, "Active tenant not found")
    membership = db.scalar(select(TenantMembership).where(
        TenantMembership.tenant_id == tenant_id, TenantMembership.subject == claims["sub"]))
    if membership and membership.active:
        return {"tenant_id": str(tenant_id), "subject": claims["sub"],
                "role": membership.role, "recovered": False}
    active_owner = db.scalar(select(TenantMembership.id).where(
        TenantMembership.tenant_id == tenant_id, TenantMembership.role == "owner",
        TenantMembership.active.is_(True)).limit(1))
    # Preserve an existing owner. A global platform-admin receives tenant admin access.
    role = "admin" if active_owner else "owner"
    if membership:
        membership.role = role
        membership.active = True
    else:
        membership = TenantMembership(tenant_id=tenant_id, subject=claims["sub"],
                                      role=role, active=True)
        db.add(membership)
    db.flush()
    action = "membership.platform_admin_access_granted" if active_owner else "membership.owner_recovered"
    audit_event(db, claims["sub"], action, "membership", membership.id,
                tenant_id, {"subject": claims["sub"], "role": role})
    db.commit()
    return {"tenant_id": str(tenant_id), "subject": claims["sub"],
            "role": role, "recovered": True}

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


class WorkflowTaskCreate(BaseModel):
    title: str = Field(min_length=2, max_length=240)
    description: str = Field(default="", max_length=4000)
    assignee_subject: str | None = Field(default=None, min_length=8, max_length=160)
    priority: str = Field(default="normal", pattern=r"^(low|normal|high|urgent)$")
    due_at: str | None = None


class WorkflowTaskUpdate(BaseModel):
    status: str = Field(pattern=r"^(open|in_progress|blocked|completed|cancelled)$")


def workflow_context(x_tenant_id: str | None, x_erp_subject: str | None,
                     x_tenant_role: str | None, db: Session) -> tuple[uuid.UUID, str, str]:
    try:
        tenant_id = uuid.UUID(str(x_tenant_id))
    except (ValueError, TypeError, AttributeError):
        raise HTTPException(400, "A valid X-Tenant-ID is required")
    if not x_erp_subject:
        raise HTTPException(401, "ERP subject header is required")
    tenant = db.get(Tenant, tenant_id)
    if not tenant or tenant.status != "active":
        raise HTTPException(404, "Active tenant not found")
    membership = db.scalar(select(TenantMembership).where(
        TenantMembership.tenant_id == tenant_id,
        TenantMembership.subject == x_erp_subject,
        TenantMembership.active.is_(True),
    ))
    if not membership:
        raise HTTPException(403, "Active tenant membership is required")
    return tenant_id, x_erp_subject, membership.role


def workflow_task_dict(task: WorkflowTask) -> dict:
    return {
        "id": str(task.id), "title": task.title, "description": task.description,
        "assignee_subject": task.assignee_subject, "priority": task.priority,
        "due_at": task.due_at.isoformat() if task.due_at else None,
        "status": task.status, "source_system": task.source_system,
        "source_ref": task.source_ref,
        "escalated_at": task.escalated_at.isoformat() if task.escalated_at else None,
        "created_at": task.created_at.isoformat() if task.created_at else None,
        "updated_at": task.updated_at.isoformat() if task.updated_at else None,
    }


@app.get("/api/v1/workflow/tasks")
def list_workflow_tasks(
    x_tenant_id: str | None = Header(default=None, alias="X-Tenant-ID"),
    x_erp_subject: str | None = Header(default=None, alias="X-ERP-Subject"),
    db: Session = Depends(db_session),
):
    tenant_id, subject, role = workflow_context(x_tenant_id, x_erp_subject, None, db)
    query = select(WorkflowTask).where(WorkflowTask.tenant_id == tenant_id)
    if role not in {"owner", "admin"}:
        query = query.where((WorkflowTask.assignee_subject == subject) | (WorkflowTask.created_by == subject))
    rows = db.scalars(query.order_by(WorkflowTask.created_at.desc()).limit(500)).all()
    return [workflow_task_dict(row) for row in rows]


@app.post("/api/v1/workflow/tasks", status_code=201)
def create_workflow_task(
    payload: WorkflowTaskCreate,
    x_tenant_id: str | None = Header(default=None, alias="X-Tenant-ID"),
    x_erp_subject: str | None = Header(default=None, alias="X-ERP-Subject"),
    db: Session = Depends(db_session),
):
    tenant_id, subject, role = workflow_context(x_tenant_id, x_erp_subject, None, db)
    if role not in {"owner", "admin", "hr", "finance", "inventory"}:
        raise HTTPException(403, "Tenant role cannot create workflow tasks")
    due_at = None
    if payload.due_at:
        from datetime import datetime
        try:
            due_at = datetime.fromisoformat(payload.due_at.replace("Z", "+00:00"))
        except ValueError:
            raise HTTPException(422, "due_at must be an ISO-8601 datetime")
    if payload.assignee_subject:
        assignee = db.scalar(select(TenantMembership).where(
            TenantMembership.tenant_id == tenant_id,
            TenantMembership.subject == payload.assignee_subject,
            TenantMembership.active.is_(True),
        ))
        if not assignee:
            raise HTTPException(422, "Assignee must be an active member of this tenant")
    task = WorkflowTask(
        tenant_id=tenant_id, title=payload.title.strip(), description=payload.description.strip(),
        assignee_subject=payload.assignee_subject, priority=payload.priority, due_at=due_at,
        status="open", source_system="manual", created_by=subject,
    )
    db.add(task)
    db.flush()
    audit_event(db, subject, "workflow.task.created", "workflow_task", task.id, tenant_id,
                {"title": task.title, "assignee_subject": task.assignee_subject})
    db.commit()
    db.refresh(task)
    return workflow_task_dict(task)


@app.patch("/api/v1/workflow/tasks/{task_id}")
def update_workflow_task(
    task_id: uuid.UUID,
    payload: WorkflowTaskUpdate,
    x_tenant_id: str | None = Header(default=None, alias="X-Tenant-ID"),
    x_erp_subject: str | None = Header(default=None, alias="X-ERP-Subject"),
    db: Session = Depends(db_session),
):
    tenant_id, subject, role = workflow_context(x_tenant_id, x_erp_subject, None, db)
    task = db.scalar(select(WorkflowTask).where(
        WorkflowTask.id == task_id, WorkflowTask.tenant_id == tenant_id
    ))
    if not task:
        raise HTTPException(404, "Workflow task not found")
    if role not in {"owner", "admin"} and task.assignee_subject != subject:
        raise HTTPException(403, "Only tenant administrators or the assigned user can update this task")
    previous = task.status
    task.status = payload.status
    audit_event(db, subject, "workflow.task.status_changed", "workflow_task", task.id, tenant_id,
                {"from": previous, "to": task.status})
    db.commit()
    db.refresh(task)
    return workflow_task_dict(task)
