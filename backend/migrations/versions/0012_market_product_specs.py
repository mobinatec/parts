"""store scraper product specifications
Revision ID: 0012_market_product_specs
Revises: 0011_market_intelligence
"""
from alembic import op
import sqlalchemy as sa
revision = "0012_market_product_specs"
down_revision = "0011_market_intelligence"
branch_labels = None
depends_on = None
def upgrade():
    op.add_column("market_prices", sa.Column("description", sa.Text(), nullable=False, server_default=""))
    op.add_column("market_prices", sa.Column("brand", sa.String(180), nullable=False, server_default=""))
    op.add_column("market_prices", sa.Column("sku", sa.String(120), nullable=False, server_default=""))
    op.add_column("market_prices", sa.Column("image_url", sa.String(1200), nullable=False, server_default=""))
def downgrade():
    op.drop_column("market_prices", "image_url")
    op.drop_column("market_prices", "sku")
    op.drop_column("market_prices", "brand")
    op.drop_column("market_prices", "description")
