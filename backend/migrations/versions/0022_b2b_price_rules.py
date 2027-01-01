"""Versioned seller and buyer-segment price rules."""
from alembic import op
import sqlalchemy as sa
revision="0022_b2b_price_rules"
down_revision="0021_marketplace_store_logo"
branch_labels=None
depends_on=None
def upgrade():
    op.create_table("commerce_price_rules",
      sa.Column("id",sa.BigInteger(),primary_key=True,autoincrement=True),
      sa.Column("seller_type",sa.String(24),nullable=False),sa.Column("seller_id",sa.String(80),nullable=False),
      sa.Column("part_id",sa.Integer(),sa.ForeignKey("parts.id",ondelete="CASCADE"),nullable=False),
      sa.Column("buyer_segment",sa.String(32),nullable=False),sa.Column("buyer_org_id",sa.String(80)),
      sa.Column("channel",sa.String(32),nullable=False),sa.Column("sale_mode",sa.String(24),nullable=False),
      sa.Column("min_qty",sa.Integer(),nullable=False,server_default="1"),sa.Column("max_qty",sa.Integer()),
      sa.Column("unit_price",sa.Numeric(18,2),nullable=False),sa.Column("currency",sa.String(3),nullable=False,server_default="IRR"),
      sa.Column("effective_from",sa.DateTime(),nullable=False),sa.Column("effective_until",sa.DateTime()),
      sa.Column("priority",sa.Integer(),nullable=False,server_default="100"),sa.Column("active",sa.Boolean(),nullable=False,server_default=sa.true()),
      sa.Column("created_by",sa.Integer(),sa.ForeignKey("users.id",ondelete="SET NULL")),sa.Column("created_at",sa.DateTime(),nullable=False,server_default=sa.func.now()),
      sa.CheckConstraint("min_qty >= 1",name="ck_commerce_price_min_qty"),sa.CheckConstraint("max_qty IS NULL OR max_qty >= min_qty",name="ck_commerce_price_max_qty"),sa.CheckConstraint("unit_price >= 0",name="ck_commerce_price_nonnegative"))
    op.create_index("ix_commerce_price_lookup","commerce_price_rules",["part_id","seller_type","seller_id","buyer_segment","channel","active"])
    op.create_index("ix_commerce_price_org","commerce_price_rules",["buyer_org_id","effective_from","effective_until"])
def downgrade():
    op.drop_index("ix_commerce_price_org",table_name="commerce_price_rules")
    op.drop_index("ix_commerce_price_lookup",table_name="commerce_price_rules")
    op.drop_table("commerce_price_rules")
