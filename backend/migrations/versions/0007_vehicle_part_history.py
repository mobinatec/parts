"""Vehicle part history and secure ownership transfer.

Revision ID: 0007_vehicle_part_history
Revises: 0006_part_identity
"""
from alembic import op
import sqlalchemy as sa

revision = "0007_vehicle_part_history"
down_revision = "0006_part_identity"
branch_labels = None
depends_on = None


def upgrade():
    # customer_vehicles was historically created by SQLAlchemy create_all at API startup,
    # rather than by an Alembic revision. Create it here when upgrading a fresh database.
    op.execute("""
        CREATE TABLE IF NOT EXISTS customer_vehicles (
            id SERIAL PRIMARY KEY,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            vehicle_id INTEGER NOT NULL REFERENCES vehicles(id),
            nickname VARCHAR(100) NOT NULL DEFAULT '',
            vin VARCHAR(17) NOT NULL DEFAULT '',
            plate_number VARCHAR(30) NOT NULL DEFAULT '',
            model_year INTEGER,
            mileage_km INTEGER NOT NULL DEFAULT 0,
            notes TEXT NOT NULL DEFAULT '',
            created_at TIMESTAMP WITHOUT TIME ZONE DEFAULT now()
        )
    """)
    op.execute("CREATE INDEX IF NOT EXISTS ix_customer_vehicles_user_id ON customer_vehicles(user_id)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_customer_vehicles_vehicle_id ON customer_vehicles(vehicle_id)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_customer_vehicles_vin ON customer_vehicles(vin)")
    op.create_table(
        "vehicle_part_service_records",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("customer_vehicle_id", sa.Integer(), sa.ForeignKey("customer_vehicles.id", ondelete="CASCADE"), nullable=False),
        sa.Column("part_id", sa.Integer(), sa.ForeignKey("parts.id"), nullable=True),
        sa.Column("part_name", sa.String(180), nullable=False, server_default=""),
        sa.Column("brand", sa.String(100), nullable=False, server_default=""),
        sa.Column("supplier_name", sa.String(180), nullable=False, server_default=""),
        sa.Column("installed_at", sa.DateTime(), nullable=True),
        sa.Column("mileage_km", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("next_due_km", sa.Integer(), nullable=True),
        sa.Column("satisfaction", sa.Integer(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now()),
    )
    op.create_index("ix_vehicle_part_service_records_customer_vehicle_id", "vehicle_part_service_records", ["customer_vehicle_id"])
    op.create_index("ix_vehicle_part_service_records_part_id", "vehicle_part_service_records", ["part_id"])
    op.create_table(
        "vehicle_ownership_transfers",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("customer_vehicle_id", sa.Integer(), sa.ForeignKey("customer_vehicles.id", ondelete="CASCADE"), nullable=False),
        sa.Column("from_user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("token", sa.String(100), nullable=False, unique=True),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.Column("used_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now()),
    )
    op.create_index("ix_vehicle_ownership_transfers_customer_vehicle_id", "vehicle_ownership_transfers", ["customer_vehicle_id"])
    op.create_index("ix_vehicle_ownership_transfers_from_user_id", "vehicle_ownership_transfers", ["from_user_id"])
    op.create_index("ix_vehicle_ownership_transfers_token", "vehicle_ownership_transfers", ["token"])


def downgrade():
    op.drop_index("ix_vehicle_ownership_transfers_token", table_name="vehicle_ownership_transfers")
    op.drop_index("ix_vehicle_ownership_transfers_from_user_id", table_name="vehicle_ownership_transfers")
    op.drop_index("ix_vehicle_ownership_transfers_customer_vehicle_id", table_name="vehicle_ownership_transfers")
    op.drop_table("vehicle_ownership_transfers")
    op.drop_index("ix_vehicle_part_service_records_part_id", table_name="vehicle_part_service_records")
    op.drop_index("ix_vehicle_part_service_records_customer_vehicle_id", table_name="vehicle_part_service_records")
    op.drop_table("vehicle_part_service_records")
