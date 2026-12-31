"""Add immutable allocation records for verified Parts gateway advances."""
from alembic import op
from app.models import Base

revision = "0005_parts_payment_allocations"
down_revision = "0004_parts_payment_references"
branch_labels = None
depends_on = None


def upgrade():
    Base.metadata.create_all(bind=op.get_bind(), checkfirst=True)


def downgrade():
    raise RuntimeError(
        "Payment allocation and journal linkage are financial audit data; "
        "restore a verified database snapshot to roll back."
    )
