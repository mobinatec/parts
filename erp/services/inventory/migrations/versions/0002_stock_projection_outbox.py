"""Add versioned outbox for publishing ERP stock projections to Parts."""
from alembic import op

from app.models import Base, StockProjectionOutbox, StockProjectionState

revision = "0002_stock_projection_outbox"
down_revision = "0001_baseline"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    Base.metadata.create_all(
        bind=bind,
        tables=[StockProjectionState.__table__, StockProjectionOutbox.__table__],
        checkfirst=True,
    )


def downgrade():
    bind = op.get_bind()
    StockProjectionOutbox.__table__.drop(bind=bind, checkfirst=True)
    StockProjectionState.__table__.drop(bind=bind, checkfirst=True)
