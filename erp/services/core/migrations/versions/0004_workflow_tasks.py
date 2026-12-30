"""Tenant-scoped workflow tasks and one-time SLA escalation metadata."""
from alembic import op
import sqlalchemy as sa

revision = "0004_workflow_tasks"
down_revision = "0003_parts_snapshot_records"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if not inspector.has_table("workflow_tasks"):
        op.create_table(
            "workflow_tasks",
            sa.Column("id", sa.Uuid(), nullable=False),
            sa.Column("tenant_id", sa.Uuid(), nullable=False),
            sa.Column("title", sa.String(length=240), nullable=False),
            sa.Column("description", sa.String(length=4000), nullable=False, server_default=""),
            sa.Column("status", sa.String(length=24), nullable=False, server_default="open"),
            sa.Column("priority", sa.String(length=16), nullable=False, server_default="normal"),
            sa.Column("assignee_subject", sa.String(length=160), nullable=True),
            sa.Column("created_by", sa.String(length=160), nullable=False),
            sa.Column("due_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("source_system", sa.String(length=80), nullable=True),
            sa.Column("source_ref", sa.String(length=180), nullable=True),
            sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("escalated_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("tenant_id", "source_system", "source_ref", name="uq_workflow_task_source"),
        )
        for name, column in (
            ("ix_workflow_tasks_tenant_id", "tenant_id"),
            ("ix_workflow_tasks_status", "status"),
            ("ix_workflow_tasks_priority", "priority"),
            ("ix_workflow_tasks_assignee_subject", "assignee_subject"),
            ("ix_workflow_tasks_due_at", "due_at"),
            ("ix_workflow_tasks_escalated_at", "escalated_at"),
            ("ix_workflow_tasks_created_at", "created_at"),
        ):
            op.create_index(name, "workflow_tasks", [column])


def downgrade():
    op.drop_table("workflow_tasks")
