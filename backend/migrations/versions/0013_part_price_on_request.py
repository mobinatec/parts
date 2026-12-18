"""allow catalog products to show contact-for-price
Revision ID: 0013_part_price_on_request
Revises: 0012_market_product_specs
"""
from alembic import op
import sqlalchemy as sa

revision = "0013_part_price_on_request"
down_revision = "0012_market_product_specs"
branch_labels = None
depends_on = None

def upgrade():
    op.add_column(
        "parts",
        sa.Column("price_on_request", sa.Boolean(), nullable=False, server_default=sa.false()),
    )

def downgrade():
    op.drop_column("parts", "price_on_request")
