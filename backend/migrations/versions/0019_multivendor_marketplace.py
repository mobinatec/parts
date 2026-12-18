"""Multi-vendor marketplace foundation.

Revision ID: 0019_multivendor_marketplace
Revises: 0018_cart_default_fix
"""
from alembic import op
import sqlalchemy as sa

revision = "0019_multivendor_marketplace"
down_revision = "0018_cart_default_fix"
branch_labels = None
depends_on = None

def upgrade():
    op.create_table(
        "marketplace_settings",
        sa.Column("id",sa.Integer(),primary_key=True),
        sa.Column("key",sa.String(80),nullable=False,unique=True),
        sa.Column("value",sa.Text(),nullable=False,server_default=""),
        sa.Column("updated_at",sa.DateTime(),server_default=sa.func.now()),
    )
    op.create_index("ix_marketplace_settings_key","marketplace_settings",["key"])
    op.create_table(
        "marketplace_stores",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("owner_user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False, unique=True),
        sa.Column("name", sa.String(180), nullable=False),
        sa.Column("slug", sa.String(180), nullable=False, unique=True),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column("phone", sa.String(24), nullable=False, server_default=""),
        sa.Column("city", sa.String(100), nullable=False, server_default=""),
        sa.Column("address", sa.Text(), nullable=False, server_default=""),
        sa.Column("national_id", sa.String(32), nullable=False, server_default=""),
        sa.Column("registration_no", sa.String(80), nullable=False, server_default=""),
        sa.Column("payout_iban", sa.String(34), nullable=False, server_default=""),
        sa.Column("payout_name", sa.String(180), nullable=False, server_default=""),
        sa.Column("plan_code", sa.String(32), nullable=False, server_default="COMMISSION"),
        sa.Column("status", sa.String(24), nullable=False, server_default="PENDING"),
        sa.Column("commission_rate", sa.Numeric(5,2), nullable=False, server_default="10"),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now()),
        sa.Column("approved_at", sa.DateTime(), nullable=True),
    )
    op.create_index("ix_marketplace_stores_owner_user_id","marketplace_stores",["owner_user_id"])
    op.create_index("ix_marketplace_stores_name","marketplace_stores",["name"])
    op.create_index("ix_marketplace_stores_slug","marketplace_stores",["slug"])
    op.create_index("ix_marketplace_stores_status","marketplace_stores",["status"])
    op.create_table(
        "marketplace_offers",
        sa.Column("id",sa.Integer(),primary_key=True),
        sa.Column("store_id",sa.Integer(),sa.ForeignKey("marketplace_stores.id",ondelete="CASCADE"),nullable=False),
        sa.Column("part_id",sa.Integer(),sa.ForeignKey("parts.id",ondelete="CASCADE"),nullable=False),
        sa.Column("price",sa.Numeric(14,2),nullable=False,server_default="0"),
        sa.Column("stock",sa.Integer(),nullable=False,server_default="0"),
        sa.Column("warranty",sa.String(100),nullable=False,server_default=""),
        sa.Column("delivery_days",sa.Integer(),nullable=False,server_default="3"),
        sa.Column("is_active",sa.Boolean(),nullable=False,server_default=sa.false()),
        sa.Column("created_at",sa.DateTime(),server_default=sa.func.now()),
        sa.UniqueConstraint("store_id","part_id",name="uq_market_offer_store_part"),
    )
    op.create_index("ix_marketplace_offers_store_id","marketplace_offers",["store_id"])
    op.create_index("ix_marketplace_offers_part_id","marketplace_offers",["part_id"])
    op.create_index("ix_marketplace_offers_is_active","marketplace_offers",["is_active"])
    op.create_table(
        "marketplace_ledger",
        sa.Column("id",sa.Integer(),primary_key=True),
        sa.Column("store_id",sa.Integer(),sa.ForeignKey("marketplace_stores.id"),nullable=False),
        sa.Column("order_id",sa.Integer(),sa.ForeignKey("orders.id"),nullable=True),
        sa.Column("order_item_id",sa.Integer(),sa.ForeignKey("order_items.id"),nullable=True),
        sa.Column("entry_type",sa.String(24),nullable=False,server_default="SALE"),
        sa.Column("gross_amount",sa.Numeric(14,2),nullable=False,server_default="0"),
        sa.Column("commission_amount",sa.Numeric(14,2),nullable=False,server_default="0"),
        sa.Column("net_amount",sa.Numeric(14,2),nullable=False,server_default="0"),
        sa.Column("status",sa.String(24),nullable=False,server_default="ON_HOLD"),
        sa.Column("note",sa.Text(),nullable=False,server_default=""),
        sa.Column("created_at",sa.DateTime(),server_default=sa.func.now()),
    )
    op.create_index("ix_marketplace_ledger_store_id","marketplace_ledger",["store_id"])
    op.create_index("ix_marketplace_ledger_order_id","marketplace_ledger",["order_id"])
    op.create_index("ix_marketplace_ledger_order_item_id","marketplace_ledger",["order_item_id"])
    op.create_index("ix_marketplace_ledger_status","marketplace_ledger",["status"])
    op.create_table(
        "marketplace_payouts",
        sa.Column("id",sa.Integer(),primary_key=True),
        sa.Column("store_id",sa.Integer(),sa.ForeignKey("marketplace_stores.id"),nullable=False),
        sa.Column("amount",sa.Numeric(14,2),nullable=False,server_default="0"),
        sa.Column("status",sa.String(24),nullable=False,server_default="REQUESTED"),
        sa.Column("reference",sa.String(120),nullable=False,server_default=""),
        sa.Column("note",sa.Text(),nullable=False,server_default=""),
        sa.Column("requested_at",sa.DateTime(),server_default=sa.func.now()),
        sa.Column("processed_at",sa.DateTime(),nullable=True),
    )
    op.create_index("ix_marketplace_payouts_store_id","marketplace_payouts",["store_id"])
    op.create_index("ix_marketplace_payouts_status","marketplace_payouts",["status"])
    op.add_column("order_items", sa.Column("seller_store_id", sa.Integer(), sa.ForeignKey("marketplace_stores.id"), nullable=True))
    op.add_column("order_items", sa.Column("marketplace_offer_id", sa.Integer(), sa.ForeignKey("marketplace_offers.id"), nullable=True))
    op.add_column("order_items", sa.Column("platform_commission", sa.Numeric(14,2), nullable=False, server_default="0"))
    op.add_column("order_items", sa.Column("seller_net", sa.Numeric(14,2), nullable=False, server_default="0"))
    op.create_index("ix_order_items_seller_store_id","order_items",["seller_store_id"])
    op.create_index("ix_order_items_marketplace_offer_id","order_items",["marketplace_offer_id"])

def downgrade():
    op.drop_index("ix_order_items_marketplace_offer_id", table_name="order_items")
    op.drop_index("ix_order_items_seller_store_id", table_name="order_items")
    op.drop_column("order_items","seller_net")
    op.drop_column("order_items","platform_commission")
    op.drop_column("order_items","marketplace_offer_id")
    op.drop_column("order_items","seller_store_id")
    op.drop_table("marketplace_payouts")
    op.drop_table("marketplace_settings")
    op.drop_table("marketplace_ledger")
    op.drop_table("marketplace_offers")
    op.drop_table("marketplace_stores")
