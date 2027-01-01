"""Add organization memberships and deterministic multi-channel price rules.

Revision ID: 0026_multichannel_commerce_foundation
Revises: 0025_chat_media_controls
"""
from alembic import op
import sqlalchemy as sa

revision = "0026_multichannel_commerce_foundation"
down_revision = "0025_chat_media_controls"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "commerce_organizations",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("external_type", sa.String(32), nullable=False, server_default="BUSINESS"),
        sa.Column("display_name", sa.String(180), nullable=False),
        sa.Column("legal_name", sa.String(180), nullable=False, server_default=""),
        sa.Column("status", sa.String(20), nullable=False, server_default="ACTIVE"),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_commerce_organizations_status", "commerce_organizations", ["status"])

    op.create_table(
        "commerce_memberships",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("organization_id", sa.BigInteger(), sa.ForeignKey("commerce_organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("role", sa.String(24), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="ACTIVE"),
        sa.Column("is_primary", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("organization_id", "user_id", "role", name="uq_commerce_membership_org_user_role"),
    )
    op.create_index("ix_commerce_memberships_user_status", "commerce_memberships", ["user_id", "status"])
    op.create_index("ix_commerce_memberships_org_role", "commerce_memberships", ["organization_id", "role"])

    op.create_table(
        "commerce_price_lists",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("code", sa.String(64), nullable=False, unique=True),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("seller_organization_id", sa.BigInteger(), sa.ForeignKey("commerce_organizations.id"), nullable=True),
        sa.Column("channel", sa.String(20), nullable=False, server_default="ANY"),
        sa.Column("sale_mode", sa.String(20), nullable=False, server_default="ANY"),
        sa.Column("currency", sa.String(3), nullable=False, server_default="IRR"),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("status", sa.String(20), nullable=False, server_default="DRAFT"),
        sa.Column("effective_from", sa.DateTime(), nullable=True),
        sa.Column("effective_to", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_commerce_price_lists_status", "commerce_price_lists", ["status"])

    op.create_table(
        "commerce_price_rules",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("price_list_id", sa.BigInteger(), sa.ForeignKey("commerce_price_lists.id", ondelete="CASCADE"), nullable=False),
        sa.Column("part_id", sa.Integer(), sa.ForeignKey("parts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("buyer_segment", sa.String(24), nullable=False, server_default="ANY"),
        sa.Column("buyer_organization_id", sa.BigInteger(), sa.ForeignKey("commerce_organizations.id"), nullable=True),
        sa.Column("min_quantity", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("max_quantity", sa.Integer(), nullable=True),
        sa.Column("unit_price_minor", sa.BigInteger(), nullable=False),
        sa.Column("priority", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("contract_reference", sa.String(100), nullable=False, server_default=""),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("min_quantity >= 1", name="ck_commerce_price_rule_min_qty"),
        sa.CheckConstraint("max_quantity IS NULL OR max_quantity >= min_quantity", name="ck_commerce_price_rule_max_qty"),
        sa.CheckConstraint("unit_price_minor >= 0", name="ck_commerce_price_rule_nonnegative_price"),
    )
    op.create_index("ix_commerce_price_rules_part_active", "commerce_price_rules", ["part_id", "is_active"])
    op.create_index("ix_commerce_price_rules_buyer_scope", "commerce_price_rules", ["buyer_segment", "buyer_organization_id"])

    op.create_table(
        "commerce_order_line_snapshots",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("order_item_id", sa.Integer(), sa.ForeignKey("order_items.id", ondelete="CASCADE"), nullable=False, unique=True),
        sa.Column("buyer_user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("buyer_organization_id", sa.BigInteger(), sa.ForeignKey("commerce_organizations.id"), nullable=True),
        sa.Column("buyer_role", sa.String(24), nullable=False, server_default="CUSTOMER"),
        sa.Column("seller_organization_id", sa.BigInteger(), sa.ForeignKey("commerce_organizations.id"), nullable=True),
        sa.Column("seller_role", sa.String(24), nullable=False, server_default="STATOR"),
        sa.Column("channel", sa.String(20), nullable=False, server_default="B2C"),
        sa.Column("sale_mode", sa.String(20), nullable=False, server_default="RETAIL"),
        sa.Column("price_list_id", sa.BigInteger(), sa.ForeignKey("commerce_price_lists.id"), nullable=True),
        sa.Column("price_rule_id", sa.BigInteger(), sa.ForeignKey("commerce_price_rules.id"), nullable=True),
        sa.Column("price_list_version", sa.Integer(), nullable=True),
        sa.Column("unit_price_minor", sa.BigInteger(), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False, server_default="IRR"),
        sa.Column("snapshot", sa.JSON(), nullable=False, server_default=sa.text("'{}'")),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_commerce_order_snapshots_buyer", "commerce_order_line_snapshots", ["buyer_user_id"])
    op.create_index("ix_commerce_order_snapshots_channel", "commerce_order_line_snapshots", ["channel", "sale_mode"])


def downgrade():
    op.drop_index("ix_commerce_order_snapshots_channel", table_name="commerce_order_line_snapshots")
    op.drop_index("ix_commerce_order_snapshots_buyer", table_name="commerce_order_line_snapshots")
    op.drop_table("commerce_order_line_snapshots")
    op.drop_index("ix_commerce_price_rules_buyer_scope", table_name="commerce_price_rules")
    op.drop_index("ix_commerce_price_rules_part_active", table_name="commerce_price_rules")
    op.drop_table("commerce_price_rules")
    op.drop_index("ix_commerce_price_lists_status", table_name="commerce_price_lists")
    op.drop_table("commerce_price_lists")
    op.drop_index("ix_commerce_memberships_org_role", table_name="commerce_memberships")
    op.drop_index("ix_commerce_memberships_user_status", table_name="commerce_memberships")
    op.drop_table("commerce_memberships")
    op.drop_index("ix_commerce_organizations_status", table_name="commerce_organizations")
    op.drop_table("commerce_organizations")
