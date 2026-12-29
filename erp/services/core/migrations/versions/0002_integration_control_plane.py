"""Add integration mapping and sync observability tables."""
from alembic import op
from app.models import Base

revision = "0002_integration_control_plane"
down_revision = "0001_baseline"
branch_labels = None
depends_on = None


def upgrade():
    # Create only the newly added tables; safe for databases already at baseline.
    Base.metadata.create_all(bind=op.get_bind(), checkfirst=True)


def downgrade():
    raise RuntimeError(
        "Integration history is operational audit data; restore a verified database snapshot to roll back."
    )
