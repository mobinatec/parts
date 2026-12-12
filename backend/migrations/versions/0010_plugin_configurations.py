"""Encrypted provider plugin settings.

Revision ID: 0010_plugin_configurations
Revises: 0009_store_commerce
"""
from alembic import op
import sqlalchemy as sa

revision = "0010_plugin_configurations"
down_revision = "0009_store_commerce"
branch_labels = None
depends_on = None

def upgrade():
    bind = op.get_bind()
    if not sa.inspect(bind).has_table("plugin_configurations"):
        op.create_table(
            "plugin_configurations",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("name", sa.String(length=80), nullable=False, unique=True),
            sa.Column("encrypted_config", sa.Text(), nullable=False),
            sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("updated_by", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
            sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        )
        op.create_index("ix_plugin_configurations_name", "plugin_configurations", ["name"], unique=True)

def downgrade():
    op.drop_index("ix_plugin_configurations_name", table_name="plugin_configurations")
    op.drop_table("plugin_configurations")
