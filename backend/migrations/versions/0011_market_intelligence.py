"""market price monitoring and missing part requests

Revision ID: 0011_market_intelligence
Revises: 0010_plugin_configurations
"""
from alembic import op
import sqlalchemy as sa

revision = "0011_market_intelligence"
down_revision = "0010_plugin_configurations"
branch_labels = None
depends_on = None

def upgrade():
    op.create_table("market_prices",
        sa.Column("id",sa.Integer(),primary_key=True),
        sa.Column("part_id",sa.Integer(),sa.ForeignKey("parts.id",ondelete="CASCADE"),nullable=False,index=True),
        sa.Column("store_name",sa.String(180),nullable=False),
        sa.Column("url",sa.String(1200),nullable=False),
        sa.Column("title",sa.String(300),nullable=False,server_default=""),
        sa.Column("competitor_price",sa.Numeric(14,2),nullable=True),
        sa.Column("currency",sa.String(12),nullable=False,server_default=""),
        sa.Column("availability",sa.String(40),nullable=False,server_default=""),
        sa.Column("verified",sa.Boolean(),nullable=False,server_default=sa.false()),
        sa.Column("status",sa.String(24),nullable=False,server_default="PENDING"),
        sa.Column("checked_at",sa.DateTime(),nullable=True))
    op.create_table("market_price_history",
        sa.Column("id",sa.Integer(),primary_key=True),
        sa.Column("source_id",sa.Integer(),sa.ForeignKey("market_prices.id",ondelete="CASCADE"),nullable=False,index=True),
        sa.Column("price",sa.Numeric(14,2),nullable=True),
        sa.Column("currency",sa.String(12),nullable=False,server_default=""),
        sa.Column("status",sa.String(24),nullable=False),
        sa.Column("checked_at",sa.DateTime(),server_default=sa.func.now(),nullable=False))
    op.create_table("missing_part_requests",
        sa.Column("id",sa.Integer(),primary_key=True),
        sa.Column("part_name",sa.String(180),nullable=False),
        sa.Column("oem",sa.String(80),nullable=False,server_default=""),
        sa.Column("vehicle",sa.String(160),nullable=False,server_default=""),
        sa.Column("contact",sa.String(120),nullable=False),
        sa.Column("phone",sa.String(24),nullable=False),
        sa.Column("note",sa.Text(),nullable=False,server_default=""),
        sa.Column("status",sa.String(24),nullable=False,server_default="NEW",index=True),
        sa.Column("admin_note",sa.Text(),nullable=False,server_default=""),
        sa.Column("ip",sa.String(64),nullable=False,server_default=""),
        sa.Column("created_at",sa.DateTime(),server_default=sa.func.now(),nullable=False))
def downgrade():
    op.drop_table("missing_part_requests")
    op.drop_table("market_price_history")
    op.drop_table("market_prices")
