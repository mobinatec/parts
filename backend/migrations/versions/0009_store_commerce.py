"""Store checkout, Zarinpal transactions, shipping and coupons.

Revision ID: 0009_store_commerce
Revises: 0008_support_ticketing
"""
from alembic import op
import sqlalchemy as sa

revision = "0009_store_commerce"
down_revision = "0008_support_ticketing"
branch_labels = None
depends_on = None


def _tables(bind):
    return set(sa.inspect(bind).get_table_names())


def _columns(bind, table):
    return {c["name"] for c in sa.inspect(bind).get_columns(table)}


def _add(bind, table, column):
    if table in _tables(bind) and column.name not in _columns(bind, table):
        op.add_column(table, column)


def upgrade():
    bind = op.get_bind()
    order_columns = [
        sa.Column("subtotal", sa.Numeric(14, 2), nullable=False, server_default="0"),
        sa.Column("discount", sa.Numeric(14, 2), nullable=False, server_default="0"),
        sa.Column("shipping_cost", sa.Numeric(14, 2), nullable=False, server_default="0"),
        sa.Column("shipping_name", sa.String(120), nullable=False, server_default=""),
        sa.Column("shipping_phone", sa.String(24), nullable=False, server_default=""),
        sa.Column("shipping_city", sa.String(100), nullable=False, server_default=""),
        sa.Column("shipping_address", sa.Text(), nullable=False, server_default=""),
        sa.Column("shipping_postal_code", sa.String(20), nullable=False, server_default=""),
        sa.Column("shipping_method", sa.String(40), nullable=False, server_default="STANDARD"),
        sa.Column("shipping_carrier", sa.String(100), nullable=False, server_default=""),
        sa.Column("tracking_code", sa.String(120), nullable=False, server_default=""),
        sa.Column("customer_note", sa.Text(), nullable=False, server_default=""),
        sa.Column("coupon_code", sa.String(40), nullable=False, server_default=""),
    ]
    for column in order_columns:
        _add(bind, "orders", column)
    _add(bind, "order_items", sa.Column("product_name", sa.String(180), nullable=False, server_default=""))
    _add(bind, "order_items", sa.Column("product_oem", sa.String(80), nullable=False, server_default=""))

    if "payment_transactions" not in _tables(bind):
        op.create_table(
            "payment_transactions",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("order_id", sa.Integer(), sa.ForeignKey("orders.id"), nullable=False),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
            sa.Column("gateway", sa.String(30), nullable=False, server_default="ZARINPAL"),
            sa.Column("authority", sa.String(100), nullable=False),
            sa.Column("ref_id", sa.String(100), nullable=False, server_default=""),
            sa.Column("amount", sa.Numeric(14, 2), nullable=False, server_default="0"),
            sa.Column("status", sa.String(30), nullable=False, server_default="PENDING"),
            sa.Column("message", sa.Text(), nullable=False, server_default=""),
            sa.Column("created_at", sa.DateTime(), server_default=sa.func.now()),
            sa.Column("verified_at", sa.DateTime(), nullable=True),
        )
        op.create_index("ix_payment_transactions_order_id", "payment_transactions", ["order_id"])
        op.create_index("ix_payment_transactions_user_id", "payment_transactions", ["user_id"])
        op.create_index("ix_payment_transactions_authority", "payment_transactions", ["authority"], unique=True)
        op.create_index("ix_payment_transactions_status", "payment_transactions", ["status"])

    if "store_coupons" not in _tables(bind):
        op.create_table(
            "store_coupons",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("code", sa.String(40), nullable=False),
            sa.Column("discount_type", sa.String(20), nullable=False, server_default="PERCENT"),
            sa.Column("discount_value", sa.Numeric(14, 2), nullable=False, server_default="0"),
            sa.Column("min_order_total", sa.Numeric(14, 2), nullable=False, server_default="0"),
            sa.Column("max_uses", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("used_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("expires_at", sa.DateTime(), nullable=True),
            sa.Column("created_at", sa.DateTime(), server_default=sa.func.now()),
        )
        op.create_index("ix_store_coupons_code", "store_coupons", ["code"], unique=True)


def downgrade():
    bind = op.get_bind()
    if "store_coupons" in _tables(bind):
        op.drop_index("ix_store_coupons_code", table_name="store_coupons")
        op.drop_table("store_coupons")
    if "payment_transactions" in _tables(bind):
        for index in ("ix_payment_transactions_status", "ix_payment_transactions_authority", "ix_payment_transactions_user_id", "ix_payment_transactions_order_id"):
            op.drop_index(index, table_name="payment_transactions")
        op.drop_table("payment_transactions")
    for name in ("product_oem", "product_name"):
        if "order_items" in _tables(bind) and name in _columns(bind, "order_items"):
            op.drop_column("order_items", name)
    for name in ("coupon_code", "customer_note", "tracking_code", "shipping_carrier", "shipping_method", "shipping_postal_code", "shipping_address", "shipping_city", "shipping_phone", "shipping_name", "shipping_cost", "discount", "subtotal"):
        if "orders" in _tables(bind) and name in _columns(bind, "orders"):
            op.drop_column("orders", name)
