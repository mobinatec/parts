"""Create tenant-scoped fiscal periods and close/reopen audit records."""
from alembic import op
from app.models import Base

revision = "0003_fiscal_periods"
down_revision = "0002_parts_business_partners"
branch_labels = None
depends_on = None


def upgrade():
    Base.metadata.create_all(bind=op.get_bind(), checkfirst=True)


def downgrade():
    raise RuntimeError(
        "Fiscal period close history is accounting control data; restore a verified database snapshot to roll back."
    )
