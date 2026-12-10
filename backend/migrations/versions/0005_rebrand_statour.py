from alembic import op
import sqlalchemy as sa

revision = "0005_rebrand_statour"
down_revision = "0004_categories_and_part_brands"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    replacements = (
        ("parts", "description"),
        ("suppliers", "description"),
        ("categories", "description"),
        ("part_brands", "description"),
        ("site_contents", "value"),
    )

    for table, column in replacements:
        bind.execute(sa.text(
            f"UPDATE {table} SET {column} = replace({column}, :old, :new) "
            f"WHERE {column} LIKE :pattern"
        ), {"old": "قطعه‌یار", "new": "استاتور", "pattern": "%قطعه‌یار%"})


def downgrade():
    bind = op.get_bind()
    replacements = (
        ("parts", "description"),
        ("suppliers", "description"),
        ("categories", "description"),
        ("part_brands", "description"),
        ("site_contents", "value"),
    )

    for table, column in replacements:
        bind.execute(sa.text(
            f"UPDATE {table} SET {column} = replace({column}, :old, :new) "
            f"WHERE {column} LIKE :pattern"
        ), {"old": "استاتور", "new": "قطعه‌یار", "pattern": "%استاتور%"})
