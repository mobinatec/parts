"""Persist unique provider transaction references for Parts payment idempotency."""
from alembic import op
from app.models import Base

revision = "0004_parts_payment_references"
down_revision = "0003_fiscal_periods"
branch_labels = None
depends_on = None


def upgrade():
    Base.metadata.create_all(bind=op.get_bind(), checkfirst=True)


def downgrade():
    raise RuntimeError(
        "Provider payment identity is financial audit data; restore a verified database snapshot to roll back."
    )
