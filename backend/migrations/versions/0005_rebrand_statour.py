from alembic import op
import sqlalchemy as sa

revision = "0005_rebrand_statour"
down_revision = "0004_categories_and_part_brands"
branch_labels = None
depends_on = None

TEXT_COLUMNS = (
    ("parts", "description"),
    ("suppliers", "description"),
    ("categories", "description"),
    ("part_brands", "description"),
    ("site_contents", "value"),
)


def _replace_existing_text(old, new):
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = set(inspector.get_table_names())

    for table, column in TEXT_COLUMNS:
        if table not in tables:
            continue
        columns = {item["name"] for item in inspector.get_columns(table)}
        if column not in columns:
            continue
        bind.execute(
            sa.text(
                f"UPDATE {table} SET {column} = replace({column}, :old, :new) "
                f"WHERE {column} LIKE :pattern"
            ),
            {"old": old, "new": new, "pattern": f"%{old}%"},
        )


def upgrade():
    _replace_existing_text("قطعه‌یار", "استاتور")


def downgrade():
    _replace_existing_text("استاتور", "قطعه‌یار")
