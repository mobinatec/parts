"""Durable outbox for ERP → Parts stock projections."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0002_stock_projection_outbox"
down_revision = "0001_baseline"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "stock_projection_outbox",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("sku", sa.String(length=80), nullable=False),
        sa.Column("available_quantity", sa.BigInteger(), nullable=False),
        sa.Column("source_version", sa.BigInteger(), nullable=False),
        sa.Column("event_id", sa.String(length=120), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="PENDING"),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("available_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("locked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("delivered_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.String(length=1000), nullable=False, server_default=""),
        sa.UniqueConstraint("tenant_id", "event_id", name="uq_stock_projection_event"),
    )
    op.create_index("ix_stock_projection_outbox_tenant_id", "stock_projection_outbox", ["tenant_id"])
    op.create_index("ix_stock_projection_delivery", "stock_projection_outbox", ["status", "available_at"])
    op.create_index("ix_stock_projection_sku_version", "stock_projection_outbox", ["tenant_id", "sku", "source_version"])


def downgrade():
    op.drop_index("ix_stock_projection_sku_version", table_name="stock_projection_outbox")
    op.drop_index("ix_stock_projection_delivery", table_name="stock_projection_outbox")
    op.drop_index("ix_stock_projection_outbox_tenant_id", table_name="stock_projection_outbox")
    op.drop_table("stock_projection_outbox")
