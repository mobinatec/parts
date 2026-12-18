"""Add store logo image."""
from alembic import op
import sqlalchemy as sa

revision = "0021_marketplace_store_logo"
down_revision = "0020_user_account_moderation"
branch_labels = None
depends_on = None

def upgrade():
    op.add_column("marketplace_stores", sa.Column("logo_url", sa.Text(), nullable=False, server_default=""))

def downgrade():
    op.drop_column("marketplace_stores", "logo_url")
