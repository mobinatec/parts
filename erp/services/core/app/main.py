import os
import secrets
import uuid
from datetime import datetime, timezone
from typing import Generator

import jwt
from fastapi import Depends, FastAPI, Header, HTTPException
from jwt import PyJWKClient
from pydantic import BaseModel, Field, ConfigDict
from sqlalchemy import select, desc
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
        due_at=datetime.now(timezone.utc) + __import__("datetime").timedelta(hours=sla_hours[priority]),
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
