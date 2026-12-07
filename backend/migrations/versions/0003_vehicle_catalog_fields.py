from alembic import op
import sqlalchemy as sa

revision = "0003_vehicle_catalog_fields"
down_revision = "0002_schema_alignment"
branch_labels = None
depends_on = None

COLUMNS = [
    sa.Column("brand_latin", sa.String(100), nullable=True),
    sa.Column("model_latin", sa.String(120), nullable=True),
    sa.Column("trim", sa.String(120), nullable=True),
    sa.Column("generation", sa.String(100), nullable=True),
    sa.Column("year_from_shamsi", sa.Integer(), nullable=True),
    sa.Column("year_to_shamsi", sa.Integer(), nullable=True),
    sa.Column("year_from_gregorian", sa.Integer(), nullable=True),
    sa.Column("year_to_gregorian", sa.Integer(), nullable=True),
    sa.Column("model_year_gregorian", sa.Integer(), nullable=True),
    sa.Column("engine_code", sa.String(100), nullable=True),
    sa.Column("transmission", sa.String(80), nullable=True),
    sa.Column("body_type", sa.String(80), nullable=True),
    sa.Column("aliases", sa.Text(), nullable=True),
]

def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing = {c["name"]: c for c in inspector.get_columns("vehicles")}

    for column in COLUMNS:
        if column.name not in existing:
            op.add_column("vehicles", column)

    # Keep old records; allow unknown years for new catalog entries.
    for name in ("year_from", "year_to"):
        col = next(c for c in sa.inspect(bind).get_columns("vehicles") if c["name"] == name)
        if not col["nullable"]:
            op.alter_column(
                "vehicles", name,
                existing_type=sa.Integer(),
                nullable=True,
            )

def downgrade():
    # Deliberately retain nullable legacy years and added columns.
    # This avoids data loss if newer catalog records already exist.
    pass
