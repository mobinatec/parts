"""Tenant-scoped mapping from Parts catalog IDs to ERP inventory stock."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect
from sqlalchemy.dialects import postgresql

revision = "0002_parts_product_mapping"
down_revision = "0001_baseline"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    inspector = inspect(bind)
    if not inspector.has_table("parts_product_mappings"):
        op.create_table(
            "parts_product_mappings",
            sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
            sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
            sa.Column("parts_part_id", sa.String(length=80), nullable=False),
            sa.Column("item_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("items.id", ondelete="RESTRICT"), nullable=False),
            sa.Column("warehouse_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("warehouses.id", ondelete="RESTRICT"), nullable=False),
            sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.UniqueConstraint("tenant_id", "parts_part_id", name="uq_parts_mapping_tenant_part"),
        )
    inspector = inspect(bind)
    indexes = {index["name"] for index in inspector.get_indexes("parts_product_mappings")}
    if "ix_parts_product_mappings_tenant_id" not in indexes:
        op.create_index("ix_parts_product_mappings_tenant_id", "parts_product_mappings", ["tenant_id"])


def downgrade():
    op.drop_index("ix_parts_product_mappings_tenant_id", table_name="parts_product_mappings")
    op.drop_table("parts_product_mappings")
