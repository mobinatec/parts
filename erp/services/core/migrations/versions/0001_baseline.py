"""Initial isolated service schema baseline.

This baseline creates the service's complete metadata for a fresh database.
The migration is intentionally irreversible; restore a database snapshot to
roll back a production baseline rather than dropping business data.
"""
from alembic import op
from app.models import Base

revision = "0001_baseline"
down_revision = None
branch_labels = None
depends_on = None

def upgrade():
    Base.metadata.create_all(bind=op.get_bind(), checkfirst=True)

def downgrade():
    raise RuntimeError("Initial ERP database baseline is irreversible; restore a verified database snapshot.")
