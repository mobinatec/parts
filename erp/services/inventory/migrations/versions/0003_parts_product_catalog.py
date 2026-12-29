"""Add Parts external product identity and catalog sync cursor."""
from alembic import op
import sqlalchemy as sa
from app.models import PartsCatalogSyncState

revision = "0003_parts_product_catalog"
down_revision = "0002_stock_projection_outbox"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    columns = {column["name"] for column in inspector.get_columns("items")}
    if "category" not in columns:
        op.add_column("items", sa.Column("category", sa.String(length=120), nullable=True))
    if "brand" not in columns:
        op.add_column("items", sa.Column("brand", sa.String(length=120), nullable=True))
    if "source_system" not in columns:
        op.add_column("items", sa.Column("source_system", sa.String(length=20), nullable=False, server_default="manual"))
        op.alter_column("items", "source_system", server_default=None)
    if "source_external_id" not in columns:
        op.add_column("items", sa.Column("source_external_id", sa.String(length=120), nullable=True))

    constraints = {constraint["name"] for constraint in sa.inspect(bind).get_unique_constraints("items")}
    if "uq_item_external_source" not in constraints:
        op.create_unique_constraint(
            "uq_item_external_source", "items",
            ["tenant_id", "source_system", "source_external_id"],
        )
    PartsCatalogSyncState.__table__.create(bind=bind, checkfirst=True)


def downgrade():
    PartsCatalogSyncState.__table__.drop(bind=op.get_bind(), checkfirst=True)
    bind = op.get_bind()
    constraints = {constraint["name"] for constraint in sa.inspect(bind).get_unique_constraints("items")}
    if "uq_item_external_source" in constraints:
        op.drop_constraint("uq_item_external_source", "items", type_="unique")
    columns = {column["name"] for column in sa.inspect(bind).get_columns("items")}
    for name in ("source_external_id", "source_system", "brand", "category"):
        if name in columns:
            op.drop_column("items", name)
