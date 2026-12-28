"""Initial isolated HR schema baseline; restore a DB snapshot to roll back."""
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
