"""Create tenant-scoped workflow tasks without modifying the legacy 0004 marker."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0005_workflow_tasks_runtime"
down_revision = "0004_workflow_tasks"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    if "workflow_tasks" in sa.inspect(bind).get_table_names():
        return
    op.create_table(
        "workflow_tasks",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("title", sa.String(240), nullable=False),
        sa.Column("description", sa.String(4000), nullable=False, server_default=""),
        sa.Column("assignee_subject", sa.String(160), nullable=True),
        sa.Column("priority", sa.String(16), nullable=False, server_default="normal"),
        sa.Column("due_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("status", sa.String(20), nullable=False, server_default="open"),
        sa.Column("source_system", sa.String(40), nullable=False, server_default="manual"),
        sa.Column("source_ref", sa.String(180), nullable=True),
        sa.Column("escalated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by", sa.String(160), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_workflow_tasks_tenant_status_created", "workflow_tasks", ["tenant_id", "status", "created_at"])
    op.create_index("ix_workflow_tasks_tenant_assignee", "workflow_tasks", ["tenant_id", "assignee_subject"])


def downgrade():
    op.drop_index("ix_workflow_tasks_tenant_assignee", table_name="workflow_tasks")
    op.drop_index("ix_workflow_tasks_tenant_status_created", table_name="workflow_tasks")
    op.drop_table("workflow_tasks")
