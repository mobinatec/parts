"""Add read-only Parts order and payment snapshot records for reconciliation."""
from alembic import op
from app.models import ExternalCommerceOrder, ExternalCommercePayment

revision = "0003_parts_commerce_snapshots"
down_revision = "0002_parts_partner_sync"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    ExternalCommerceOrder.__table__.create(bind=bind, checkfirst=True)
    ExternalCommercePayment.__table__.create(bind=bind, checkfirst=True)


def downgrade():
    ExternalCommercePayment.__table__.drop(bind=op.get_bind(), checkfirst=True)
    ExternalCommerceOrder.__table__.drop(bind=op.get_bind(), checkfirst=True)
