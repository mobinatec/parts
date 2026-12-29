"""Add tenant-scoped Parts customer/supplier master records."""
from alembic import op
from . import __name__  # keep Alembic revision module importable
from app.models import Base

revision = "0002_parts_business_partners"
down_revision = "0001_baseline"
branch_labels = None
depends_on = None


def upgrade():
    Base.metadata.create_all(bind=op.get_bind(), checkfirst=True)


def downgrade():
    raise RuntimeError(
        "Business partner master data is operational integration history; restore a verified database snapshot to roll back."
    )
