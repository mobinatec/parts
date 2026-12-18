"""Add per-product online cart availability and customer explanation.

Revision ID: 0017_part_cart_control
Revises: 0016_catalog_commerce
"""
from alembic import op
import sqlalchemy as sa

revision = "0017_part_cart_control"
down_revision = "0016_catalog_commerce"
branch_labels = None
depends_on = None

def upgrade():
    op.add_column("parts", sa.Column("cart_enabled", sa.Boolean(), nullable=False, server_default=sa.true()))
    op.add_column("parts", sa.Column("cart_disabled_reason", sa.Text(), nullable=False, server_default=""))

def downgrade():
    op.drop_column("parts", "cart_disabled_reason")
    op.drop_column("parts", "cart_enabled")
