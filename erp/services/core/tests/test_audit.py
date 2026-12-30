import os

os.environ.setdefault("DATABASE_URL", "sqlite://")
os.environ.setdefault("OIDC_ISSUER", "https://identity.test.invalid/realms/statour")
os.environ.setdefault("ERP_INTERNAL_SERVICE_TOKEN", "test-internal-token")

import uuid
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.main import audit_event
from app.models import AuditEvent, Base


def test_audit_events_are_tenant_scoped_append_records():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    tenant_id = uuid.uuid4()
    with Session(engine) as db:
        audit_event(db, "actor-subject", "membership.granted_or_updated",
                    "membership", "membership-1", tenant_id,
                    {"subject": "member-subject", "role": "finance"})
        db.commit()
        events = db.scalars(select(AuditEvent).where(AuditEvent.tenant_id == tenant_id)).all()
        assert len(events) == 1
        event = events[0]
        assert event.actor_subject == "actor-subject"
        assert event.action == "membership.granted_or_updated"
        assert event.details["role"] == "finance"
        assert event.resource_id == "membership-1"

def test_platform_membership_list_grant_and_revoke_are_audited():
    from app.main import MembershipInput, add_member, list_tenant_members, revoke_member
    from app.models import Tenant, TenantMembership

    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    tenant_id = uuid.uuid4()
    admin = {"sub": "platform-admin-subject"}
    with Session(engine) as db:
        db.add(Tenant(id=tenant_id, slug="membership-admin", name="Membership Admin"))
        db.commit()

        created = add_member(
            tenant_id, MembershipInput(subject="finance-user-subject", role="finance"),
            claims=admin, db=db,
        )
        assert created["active"] is True
        assert created["role"] == "finance"

        rows = list_tenant_members(tenant_id, _=admin, db=db)
        assert len(rows) == 1
        assert rows[0]["subject"] == "finance-user-subject"
        assert rows[0]["active"] is True
        membership_id = rows[0]["id"]

        revoked = revoke_member(
            tenant_id, "finance-user-subject", claims=admin, db=db,
        )
        assert revoked["revoked"] is True
        rows = list_tenant_members(tenant_id, _=admin, db=db)
        assert rows[0]["active"] is False

        events = db.scalars(select(AuditEvent).where(AuditEvent.tenant_id == tenant_id).order_by(AuditEvent.created_at)).all()
        assert {event.action for event in events} == {
            "membership.granted_or_updated", "membership.revoked"
        }
        assert {event.resource_id for event in events} == {membership_id}
