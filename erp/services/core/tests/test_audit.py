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
