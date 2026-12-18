"""Add price policy scopes and product pricing metadata.

Revision ID: 0014_pricing_policy_center
Revises: 0013_part_price_on_request
"""
from alembic import op
import sqlalchemy as sa

revision = "0014_pricing_policy_center"
down_revision = "0013_part_price_on_request"
branch_labels = None
depends_on = None

def upgrade():
    op.add_column("parts", sa.Column("price_mode", sa.String(length=24), nullable=False, server_default="FIXED"))
    op.add_column("parts", sa.Column("compare_at_price", sa.Numeric(14, 2), nullable=True))
    op.add_column("parts", sa.Column("pricing_group", sa.String(length=120), nullable=False, server_default=""))
    op.create_index("ix_parts_pricing_group", "parts", ["pricing_group"])
    op.create_table(
        "pricing_policies",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("scope_type", sa.String(length=24), nullable=False),
        sa.Column("scope_value", sa.String(length=180), nullable=False, server_default=""),
        sa.Column("price_mode", sa.String(length=24), nullable=False, server_default="FIXED"),
        sa.Column("price", sa.Numeric(14, 2), nullable=True),
        sa.Column("discount_type", sa.String(length=16), nullable=False, server_default="PERCENT"),
        sa.Column("discount_value", sa.Numeric(14, 2), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now()),
        sa.UniqueConstraint("scope_type", "scope_value", name="uq_pricing_policy_scope"),
    )
    op.create_index("ix_pricing_policies_scope_type", "pricing_policies", ["scope_type"])
    op.create_index("ix_pricing_policies_is_active", "pricing_policies", ["is_active"])

def downgrade():
    op.drop_index("ix_pricing_policies_is_active", table_name="pricing_policies")
    op.drop_index("ix_pricing_policies_scope_type", table_name="pricing_policies")
    op.drop_table("pricing_policies")
    op.drop_index("ix_parts_pricing_group", table_name="parts")
    op.drop_column("parts", "pricing_group")
    op.drop_column("parts", "compare_at_price")
    op.drop_column("parts", "price_mode")
