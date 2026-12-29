"""Tenant-scoped workflow task queue.

Revision ID: 0002_workflow_tasks
Revises: 0001_baseline
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0002_workflow_tasks"
down_revision = "0001_baseline"
branch_labels = None
depends_on = None


def upgrade():
    # The 0001 bootstrap migration creates current metadata on a fresh database.
    # Existing deployments stamped at 0001 still need this additive table migration.
    if sa.inspect(op.get_bind()).has_table("workflow_tasks"):
        return
    op.create_table(
        "workflow_tasks",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.String(length=240), nullable=False),
        sa.Column("description", sa.String(length=4000), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("priority", sa.String(length=16), nullable=False),
        sa.Column("assignee_subject", sa.String(length=160), nullable=True),
        sa.Column("created_by", sa.String(length=160), nullable=False),
        sa.Column("due_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("source_system", sa.String(length=80), nullable=True),
        sa.Column("source_ref", sa.String(length=180), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("tenant_id", "source_system", "source_ref", name="uq_workflow_task_source"),
    )
    op.create_index("ix_workflow_tasks_tenant_id", "workflow_tasks", ["tenant_id"])
    op.create_index("ix_workflow_tasks_status", "workflow_tasks", ["status"])
    op.create_index("ix_workflow_tasks_priority", "workflow_tasks", ["priority"])
    op.create_index("ix_workflow_tasks_assignee_subject", "workflow_tasks", ["assignee_subject"])
    op.create_index("ix_workflow_tasks_due_at", "workflow_tasks", ["due_at"])
    op.create_index("ix_workflow_tasks_created_at", "workflow_tasks", ["created_at"])


def downgrade():
    op.drop_table("workflow_tasks")
