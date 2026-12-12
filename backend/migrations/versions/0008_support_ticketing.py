"""CRM support tickets and conversation history.

Revision ID: 0008_support_ticketing
Revises: 0007_vehicle_part_history
"""
from alembic import op
import sqlalchemy as sa

revision = "0008_support_ticketing"
down_revision = "0007_vehicle_part_history"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "support_tickets",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("ticket_number", sa.String(24), nullable=False, server_default=""),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("assigned_to_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("requester_name", sa.String(120), nullable=False),
        sa.Column("requester_phone", sa.String(24), nullable=False),
        sa.Column("requester_email", sa.String(254), nullable=False, server_default=""),
        sa.Column("subject", sa.String(180), nullable=False),
        sa.Column("category", sa.String(40), nullable=False, server_default="GENERAL"),
        sa.Column("status", sa.String(32), nullable=False, server_default="NEW"),
        sa.Column("priority", sa.String(20), nullable=False, server_default="NORMAL"),
        sa.Column("first_response_due_at", sa.DateTime(), nullable=True),
        sa.Column("first_responded_at", sa.DateTime(), nullable=True),
        sa.Column("resolved_at", sa.DateTime(), nullable=True),
        sa.Column("last_activity_at", sa.DateTime(), server_default=sa.func.now()),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now()),
        sa.UniqueConstraint("ticket_number", name="uq_support_tickets_ticket_number"),
    )
    for col in ("user_id", "assigned_to_id", "requester_phone", "category", "status", "priority", "last_activity_at", "created_at"):
        op.create_index(f"ix_support_tickets_{col}", "support_tickets", [col])
    op.create_table(
        "support_ticket_messages",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("ticket_id", sa.Integer(), sa.ForeignKey("support_tickets.id", ondelete="CASCADE"), nullable=False),
        sa.Column("author_user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("author_name", sa.String(120), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("is_internal", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now()),
    )
    for col in ("ticket_id", "author_user_id", "is_internal", "created_at"):
        op.create_index(f"ix_support_ticket_messages_{col}", "support_ticket_messages", [col])


def downgrade():
    for col in ("ticket_id", "author_user_id", "is_internal", "created_at"):
        op.drop_index(f"ix_support_ticket_messages_{col}", table_name="support_ticket_messages")
    op.drop_table("support_ticket_messages")
    for col in ("user_id", "assigned_to_id", "requester_phone", "category", "status", "priority", "last_activity_at", "created_at"):
        op.drop_index(f"ix_support_tickets_{col}", table_name="support_tickets")
    op.drop_table("support_tickets")
