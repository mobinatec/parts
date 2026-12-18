"""Remove legacy display and test wording from stored site content.

Revision ID: 0015_remove_legacy_display_copy
Revises: 0014_pricing_policy_center
"""
from alembic import op
import sqlalchemy as sa

revision = "0015_remove_legacy_display_copy"
down_revision = "0014_pricing_policy_center"
branch_labels = None
depends_on = None

def upgrade():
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
        present = {c["name"] for c in inspector.get_columns(table)}
        for column in columns:
            if column not in present:
                continue
            quoted = f'"{column}"'
            op.execute(sa.text(
                f"UPDATE {table} SET {quoted} = "
                f"REPLACE(REPLACE(REPLACE(REPLACE(COALESCE({quoted}, ''), 'نمایشی', 'اطلاعات نمونه'), "
                f"'نمایش', 'مشاهده'), 'آزمایشی', 'غیرفعال'), 'آزمایش', 'بررسی') "
                f"WHERE {quoted} LIKE '%نمایش%' OR {quoted} LIKE '%آزمایشی%' OR {quoted} LIKE '%آزمایش%'"
            ))

def downgrade():
    # Original copy is intentionally not reconstructed.
    pass
