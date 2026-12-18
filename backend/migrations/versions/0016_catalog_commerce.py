"""Add configurable product groups, wholesale pricing and advertisements.

Revision ID: 0016_catalog_commerce
Revises: 0015_remove_legacy_display_copy
"""
from alembic import op
import sqlalchemy as sa

revision = "0016_catalog_commerce"
down_revision = "0015_remove_legacy_display_copy"
branch_labels = None
depends_on = None

def upgrade():
    op.add_column("parts", sa.Column("wholesale_price", sa.Numeric(14, 2), nullable=True))
    op.add_column("parts", sa.Column("wholesale_min_qty", sa.Integer(), nullable=False, server_default="1"))
    op.add_column("parts", sa.Column("sales_mode", sa.String(24), nullable=False, server_default="BOTH"))
    op.add_column("parts", sa.Column("custom_attributes", sa.Text(), nullable=False, server_default="{}"))
    op.create_table("product_groups",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(140), nullable=False),
        sa.Column("slug", sa.String(160), nullable=False, unique=True),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column("group_type", sa.String(32), nullable=False, server_default="CUSTOM"),
        sa.Column("criteria_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now()),
    )
    op.create_index("ix_product_groups_name", "product_groups", ["name"])
    op.create_index("ix_product_groups_is_active", "product_groups", ["is_active"])
    op.create_table("part_group_links",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("part_id", sa.Integer(), sa.ForeignKey("parts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("group_id", sa.Integer(), sa.ForeignKey("product_groups.id", ondelete="CASCADE"), nullable=False),
        sa.UniqueConstraint("part_id", "group_id", name="uq_part_group_link"),
    )
    op.create_index("ix_part_group_links_part_id", "part_group_links", ["part_id"])
    op.create_index("ix_part_group_links_group_id", "part_group_links", ["group_id"])
    op.create_table("advertisements",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("title", sa.String(180), nullable=False),
        sa.Column("subtitle", sa.String(300), nullable=False, server_default=""),
        sa.Column("image_url", sa.String(700), nullable=False, server_default=""),
        sa.Column("target_url", sa.String(700), nullable=False, server_default=""),
        sa.Column("placement", sa.String(40), nullable=False, server_default="HOME_HERO"),
        sa.Column("offer_code", sa.String(80), nullable=False, server_default=""),
        sa.Column("starts_at", sa.DateTime(), nullable=True),
        sa.Column("ends_at", sa.DateTime(), nullable=True),
        sa.Column("priority", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now()),
    )
    op.create_index("ix_advertisements_placement", "advertisements", ["placement"])
    op.create_index("ix_advertisements_is_active", "advertisements", ["is_active"])

    # Replace legacy customer-facing sample labels created by earlier seed and cleanup revisions.
    targets = {
        "parts": ("name", "brand", "category", "warranty", "description", "technical_specs"),
        "suppliers": ("name", "description"),
        "users": ("full_name", "company_name", "notes"),
        "categories": ("name", "description"),
        "part_brands": ("name", "description"),
        "site_contents": ("value",),
        "part_diagrams": ("title", "instructions"),
        "rfqs": ("note",),
        "quotes": ("note",),
        "orders": ("customer_note",),
        "order_tracking_events": ("title", "description", "carrier"),
        "part_warranties": ("note",),
        "vehicle_part_service_records": ("part_name", "supplier_name", "notes"),
        "customer_vehicles": ("nickname", "notes"),
        "support_tickets": ("subject",),
        "support_ticket_messages": ("body",),
        "supplier_memory": ("preferred_brands", "preferred_categories", "notes"),
        "missing_part_requests": ("part_name", "note", "admin_note"),
        "part_image_requests": ("description", "admin_note"),
        "part_image_shares": ("suggested_part_name", "note"),
        "market_prices": ("store_name", "title", "description", "brand"),
        "messages": ("body",),
        "notifications": ("title", "body"),
        "conversations": ("subject",),
    }
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing = set(inspector.get_table_names())
    for table, columns in targets.items():
        if table not in existing:
            continue
        present = {column["name"] for column in inspector.get_columns(table)}
        for column in columns:
            if column not in present:
                continue
            quoted = f'"{column}"'
            op.execute(sa.text(
                f"UPDATE {table} SET {quoted} = "
                f"REPLACE(REPLACE(REPLACE(REPLACE(REPLACE(REPLACE(COALESCE({quoted}, ''), 'برای نمونه', 'برای مثال'), 'اطلاعات نمونه', 'اطلاعات ثبت‌نشده'), 'نمونه ', ''), ' نمونه', ''), 'نمایشی', ''), 'آزمایشی', 'بررسی') "
                f"WHERE {quoted} LIKE '%اطلاعات نمونه%' OR {quoted} LIKE '%نمایشی%' OR {quoted} LIKE '%آزمایشی%' OR {quoted} LIKE '%نمونه%'"
            ))


def downgrade():
    op.drop_index("ix_advertisements_is_active", table_name="advertisements")
    op.drop_index("ix_advertisements_placement", table_name="advertisements")
    op.drop_table("advertisements")
    op.drop_index("ix_part_group_links_group_id", table_name="part_group_links")
    op.drop_index("ix_part_group_links_part_id", table_name="part_group_links")
    op.drop_table("part_group_links")
    op.drop_index("ix_product_groups_is_active", table_name="product_groups")
    op.drop_index("ix_product_groups_name", table_name="product_groups")
    op.drop_table("product_groups")
    op.drop_column("parts", "custom_attributes")
    op.drop_column("parts", "sales_mode")
    op.drop_column("parts", "wholesale_min_qty")
    op.drop_column("parts", "wholesale_price")
