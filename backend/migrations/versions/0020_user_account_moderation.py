"""Add account moderation fields to users.

Revision ID: 0020_user_account_moderation
Revises: 0019_multivendor_marketplace
"""
from alembic import op
import sqlalchemy as sa

revision = "0020_user_account_moderation"
down_revision = "0019_multivendor_marketplace"
branch_labels = None
depends_on = None

def upgrade():
    op.add_column("users", sa.Column("account_status", sa.String(24), nullable=False, server_default="ACTIVE"))
    op.add_column("users", sa.Column("status_reason", sa.Text(), nullable=False, server_default=""))
    op.add_column("users", sa.Column("status_updated_at", sa.DateTime(), nullable=True))
    op.create_index("ix_users_account_status", "users", ["account_status"])

def downgrade():
    op.drop_index("ix_users_account_status", table_name="users")
    op.drop_column("users", "status_updated_at")
    op.drop_column("users", "status_reason")
    op.drop_column("users", "account_status")
