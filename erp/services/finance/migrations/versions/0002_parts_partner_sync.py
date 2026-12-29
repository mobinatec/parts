"""Add external customer and seller master data from Parts."""
from alembic import op
from app.models import BusinessPartner, PartsPartnerSyncState

revision = "0002_parts_partner_sync"
down_revision = "0001_baseline"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    BusinessPartner.__table__.create(bind=bind, checkfirst=True)
    PartsPartnerSyncState.__table__.create(bind=bind, checkfirst=True)


def downgrade():
    PartsPartnerSyncState.__table__.drop(bind=op.get_bind(), checkfirst=True)
    BusinessPartner.__table__.drop(bind=op.get_bind(), checkfirst=True)
