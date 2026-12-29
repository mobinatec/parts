"""Persist idempotent raw snapshots imported from Parts for mapping and downstream workflows."""
from alembic import op
from app.models import Base

revision = "0003_parts_snapshot_records"
down_revision = "0002_integration_control_plane"
branch_labels = None
depends_on = None


def upgrade():
    Base.metadata.create_all(bind=op.get_bind(), checkfirst=True)


def downgrade():
    raise RuntimeError(
        "Imported source snapshots are operational integration history; restore a verified database snapshot to roll back."
    )
