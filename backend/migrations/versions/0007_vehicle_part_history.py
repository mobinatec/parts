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
