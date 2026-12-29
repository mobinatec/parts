"""Add one-time SLA escalation timestamp to workflow tasks.

Revision ID: 0003_workflow_sla
Revises: 0002_workflow_tasks
"""
from alembic import op
import sqlalchemy as sa

revision = "0003_workflow_sla"
down_revision = "0002_workflow_tasks"
branch_labels = None
depends_on = None


def upgrade():
    columns = {column["name"] for column in sa.inspect(op.get_bind()).get_columns("workflow_tasks")}
    if "escalated_at" not in columns:
        op.add_column("workflow_tasks", sa.Column("escalated_at", sa.DateTime(timezone=True), nullable=True))
        op.create_index("ix_workflow_tasks_escalated_at", "workflow_tasks", ["escalated_at"])


def downgrade():
    columns = {column["name"] for column in sa.inspect(op.get_bind()).get_columns("workflow_tasks")}
    if "escalated_at" in columns:
        op.drop_index("ix_workflow_tasks_escalated_at", table_name="workflow_tasks")
        op.drop_column("workflow_tasks", "escalated_at")
