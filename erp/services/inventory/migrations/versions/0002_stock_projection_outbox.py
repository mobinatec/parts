"""Durable outbox for ERP → Parts stock projections."""
from alembic import op
from app.models import StockProjectionOutbox

revision = "0002_stock_projection_outbox"
down_revision = "0001_baseline"
branch_labels = None
depends_on = None


def upgrade():
    # The initial baseline uses current SQLAlchemy metadata with checkfirst=True.
    # This targeted create is therefore safe for both fresh and existing databases.
    StockProjectionOutbox.__table__.create(bind=op.get_bind(), checkfirst=True)


def downgrade():
    StockProjectionOutbox.__table__.drop(bind=op.get_bind(), checkfirst=True)
