from alembic import op
import sqlalchemy as sa

revision = "0004_categories_and_part_brands"
down_revision = "0003_vehicle_catalog_fields"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "categories",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(120), nullable=False, unique=True),
        sa.Column("slug", sa.String(140), nullable=False, unique=True),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column("parent_id", sa.Integer(), sa.ForeignKey("categories.id"), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now()),
    )
    op.create_index("ix_categories_name", "categories", ["name"])
    op.create_index("ix_categories_slug", "categories", ["slug"])
    op.create_index("ix_categories_parent_id", "categories", ["parent_id"])

    op.create_table(
        "part_brands",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(120), nullable=False, unique=True),
        sa.Column("slug", sa.String(140), nullable=False, unique=True),
        sa.Column("country", sa.String(80), nullable=False, server_default=""),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now()),
    )
    op.create_index("ix_part_brands_name", "part_brands", ["name"])
    op.create_index("ix_part_brands_slug", "part_brands", ["slug"])

    op.add_column("parts", sa.Column("category_id", sa.Integer(), nullable=True))
    op.add_column("parts", sa.Column("brand_id", sa.Integer(), nullable=True))
    op.create_index("ix_parts_category_id", "parts", ["category_id"])
    op.create_index("ix_parts_brand_id", "parts", ["brand_id"])
    op.create_foreign_key(
        "fk_parts_category_id_categories",
        "parts", "categories", ["category_id"], ["id"]
    )
    op.create_foreign_key(
        "fk_parts_brand_id_part_brands",
        "parts", "part_brands", ["brand_id"], ["id"]
    )


def downgrade():
    op.drop_constraint("fk_parts_brand_id_part_brands", "parts", type_="foreignkey")
    op.drop_constraint("fk_parts_category_id_categories", "parts", type_="foreignkey")
    op.drop_index("ix_parts_brand_id", table_name="parts")
    op.drop_index("ix_parts_category_id", table_name="parts")
    op.drop_column("parts", "brand_id")
    op.drop_column("parts", "category_id")
    op.drop_index("ix_part_brands_slug", table_name="part_brands")
    op.drop_index("ix_part_brands_name", table_name="part_brands")
    op.drop_table("part_brands")
    op.drop_index("ix_categories_parent_id", table_name="categories")
    op.drop_index("ix_categories_slug", table_name="categories")
    op.drop_index("ix_categories_name", table_name="categories")
    op.drop_table("categories")
