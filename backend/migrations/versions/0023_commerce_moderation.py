"""Mandatory moderation for catalogue, seller offers and auction/tender listings."""
from alembic import op
import sqlalchemy as sa
revision="0023_commerce_moderation"
down_revision="0022_b2b_price_rules"
branch_labels=None
depends_on=None
def upgrade():
    op.add_column("parts",sa.Column("approval_status",sa.String(24),nullable=False,server_default="PENDING"))
    op.add_column("parts",sa.Column("approval_note",sa.Text(),nullable=False,server_default=""))
    op.add_column("parts",sa.Column("reviewed_at",sa.DateTime(),nullable=True))
    op.add_column("parts",sa.Column("reviewed_by",sa.Integer(),sa.ForeignKey("users.id"),nullable=True))
    op.create_index("ix_parts_approval_status","parts",["approval_status"])
    op.add_column("supplier_inventory",sa.Column("approval_status",sa.String(24),nullable=False,server_default="PENDING"))
    op.add_column("supplier_inventory",sa.Column("approval_note",sa.Text(),nullable=False,server_default=""))
    op.add_column("supplier_inventory",sa.Column("reviewed_at",sa.DateTime(),nullable=True))
    op.add_column("supplier_inventory",sa.Column("reviewed_by",sa.Integer(),sa.ForeignKey("users.id"),nullable=True))
    op.create_index("ix_supplier_inventory_approval_status","supplier_inventory",["approval_status"])
    op.add_column("marketplace_offers",sa.Column("approval_status",sa.String(24),nullable=False,server_default="PENDING"))
    op.add_column("marketplace_offers",sa.Column("approval_note",sa.Text(),nullable=False,server_default=""))
    op.add_column("marketplace_offers",sa.Column("reviewed_at",sa.DateTime(),nullable=True))
    op.add_column("marketplace_offers",sa.Column("reviewed_by",sa.Integer(),sa.ForeignKey("users.id"),nullable=True))
    op.create_index("ix_marketplace_offers_approval_status","marketplace_offers",["approval_status"])
    op.execute("UPDATE marketplace_offers SET approval_status='PENDING', is_active=FALSE")
    op.execute("UPDATE marketplace_products SET status='PENDING' WHERE status='ACTIVE'")
    op.create_table("commerce_listings",
      sa.Column("id",sa.Integer(),primary_key=True,autoincrement=True),
      sa.Column("listing_type",sa.String(24),nullable=False),
      sa.Column("seller_user_id",sa.Integer(),sa.ForeignKey("users.id"),nullable=True),
      sa.Column("title",sa.String(220),nullable=False),sa.Column("description",sa.Text(),nullable=False,server_default=""),
      sa.Column("payload",sa.Text(),nullable=False,server_default="{}"),
      sa.Column("status",sa.String(24),nullable=False,server_default="PENDING"),
      sa.Column("approval_note",sa.Text(),nullable=False,server_default=""),
      sa.Column("reviewed_at",sa.DateTime(),nullable=True),
      sa.Column("reviewed_by",sa.Integer(),sa.ForeignKey("users.id"),nullable=True),
      sa.Column("created_at",sa.DateTime(),nullable=False,server_default=sa.func.now()))
    op.create_index("ix_commerce_listings_type","commerce_listings",["listing_type"])
    op.create_index("ix_commerce_listings_status","commerce_listings",["status"])
    op.create_index("ix_commerce_listings_seller","commerce_listings",["seller_user_id"])
def downgrade():
    op.drop_index("ix_commerce_listings_seller",table_name="commerce_listings")
    op.drop_index("ix_commerce_listings_status",table_name="commerce_listings")
    op.drop_index("ix_commerce_listings_type",table_name="commerce_listings")
    op.drop_table("commerce_listings")
    op.drop_index("ix_supplier_inventory_approval_status",table_name="supplier_inventory")
    op.drop_column("supplier_inventory","reviewed_by");op.drop_column("supplier_inventory","reviewed_at")
    op.drop_column("supplier_inventory","approval_note");op.drop_column("supplier_inventory","approval_status")
    op.drop_index("ix_marketplace_offers_approval_status",table_name="marketplace_offers")
    op.drop_column("marketplace_offers","reviewed_by");op.drop_column("marketplace_offers","reviewed_at")
    op.drop_column("marketplace_offers","approval_note");op.drop_column("marketplace_offers","approval_status")
    op.drop_index("ix_parts_approval_status",table_name="parts")
    op.drop_column("parts","reviewed_by");op.drop_column("parts","reviewed_at")
    op.drop_column("parts","approval_note");op.drop_column("parts","approval_status")
